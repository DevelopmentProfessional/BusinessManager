"""
DATABASE ENGINE & SESSION
Connects to the shared PostgreSQL database. Uses the same connection URL
as the internal API but is a completely independent process.

Connection pooling is intentionally conservative (pool_size=3, max_overflow=5)
to avoid exhausting Postgres connections shared with the internal API.
"""
import os
import logging
from sqlmodel import Session, create_engine, SQLModel
from sqlalchemy import text
from db_config import DATABASE_URL

logger = logging.getLogger(__name__)

# Normalise postgres:// → postgresql+psycopg:// for psycopg v3
_url = DATABASE_URL
if _url.startswith("postgres://"):
    _url = _url.replace("postgres://", "postgresql+psycopg://", 1)
elif _url.startswith("postgresql://") and "+psycopg" not in _url:
    _url = _url.replace("postgresql://", "postgresql+psycopg://", 1)

engine = create_engine(
    _url,
    pool_pre_ping=True,
    pool_recycle=300,
    pool_size=3,       # conservative — shares DB with internal API
    max_overflow=5,
    echo=False,
)


def get_session():
    """FastAPI dependency that yields a database session."""
    with Session(engine) as session:
        yield session


def create_client_tables():
    """Create any tables defined in models.py that don't exist yet."""
    import models  # noqa — triggers SQLModel metadata registration
    SQLModel.metadata.create_all(engine)
    _ensure_client_auth_columns()
    _ensure_client_order_workflow_columns()
    _ensure_company_profile_columns()
    _ensure_app_settings_stripe_columns()


def _ensure_columns(conn, table: str, columns: list[tuple[str, str]]):
    """Add each (column, definition) to table if not already present."""
    existing = {
        row[0] for row in conn.execute(text(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema='public' AND table_name=:t"
        ), {"t": table}).fetchall()
    }
    for col, definition in columns:
        if col not in existing:
            # Quote table name to handle reserved words like "user"
            conn.execute(text(f'ALTER TABLE "{table}" ADD COLUMN {col} {definition}'))


def _ensure_client_auth_columns():
    """Keep shared client account-claim fields available in the client service."""
    try:
        with engine.begin() as conn:
            _ensure_columns(conn, "client", [
                ("password_hash", "VARCHAR"),
                ("email_verified", "BOOLEAN NOT NULL DEFAULT FALSE"),
                ("email_verification_code_hash", "VARCHAR"),
                ("email_verification_expires_at", "TIMESTAMP"),
                ("email_verification_sent_at", "TIMESTAMP"),
                ("email_verification_attempts", "INTEGER NOT NULL DEFAULT 0"),
                ("last_login", "TIMESTAMP"),
                ("reset_token", "VARCHAR"),
                ("reset_token_expires", "TIMESTAMP"),
            ])
    except Exception as exc:
        logger.exception("Client account schema migration failed: %s", exc)
        raise


def _ensure_client_order_workflow_columns():
    """Patch existing tables with all columns needed by the client portal."""
    try:
        with engine.begin() as conn:
            # ── client_order ──────────────────────────────────────────────────
            _ensure_columns(conn, "client_order", [
                ("employee_id",           "UUID"),
                ("paid_at",               "TIMESTAMP"),
                ("fulfilled_at",          "TIMESTAMP"),
                ("inventory_deducted_at", "TIMESTAMP"),
            ])

            # ── client_order_item ─────────────────────────────────────────────
            _ensure_columns(conn, "client_order_item", [
                ("options_json", "TEXT"),
            ])

            # ── user (lunch scheduling) ───────────────────────────────────────
            _ensure_columns(conn, "user", [
                ("lunch_start",            "VARCHAR"),
                ("lunch_duration_minutes", "INTEGER"),
            ])

            # ── inventory (procurement lead time) ─────────────────────────────
            _ensure_columns(conn, "inventory", [
                ("min_stock_level",       "INTEGER NOT NULL DEFAULT 10"),
                ("procurement_lead_days", "INTEGER"),
            ])

            # Status normalisation
            conn.execute(text(
                "UPDATE client_order SET status = 'payment_pending' WHERE status = 'pending'"
            ))
            conn.execute(text(
                "UPDATE client_order SET status = 'ordered',"
                " paid_at = COALESCE(paid_at, updated_at, created_at)"
                " WHERE status = 'paid'"
            ))
    except Exception as exc:
        logger.exception("Best-effort client-api migration attempt failed while patching shared DB schema: %s", exc)


def _ensure_company_profile_columns():
    """Ensure company table has canonical profile fields used by client portal."""
    try:
        with engine.begin() as conn:
            _ensure_columns(conn, "company", [
                ("company_email", "VARCHAR"),
                ("company_phone", "VARCHAR"),
                ("company_address", "TEXT"),
                ("logo_data", "BYTEA"),
                ("tax_rate", "DOUBLE PRECISION NOT NULL DEFAULT 0.0"),
            ])
    except Exception as exc:
        logger.exception("Best-effort company profile migration failed: %s", exc)


def _ensure_app_settings_stripe_columns():
    """Ensure app_settings has Stripe configuration columns for runtime payment processing."""
    try:
        with engine.begin() as conn:
            _ensure_columns(conn, "app_settings", [
                ("stripe_enabled", "BOOLEAN NOT NULL DEFAULT FALSE"),
                ("stripe_mode", "VARCHAR NOT NULL DEFAULT 'test'"),
                ("stripe_test_publishable_key", "VARCHAR"),
                ("stripe_test_secret_key", "VARCHAR"),
                ("stripe_test_webhook_secret", "VARCHAR"),
                ("stripe_live_publishable_key", "VARCHAR"),
                ("stripe_live_secret_key", "VARCHAR"),
                ("stripe_live_webhook_secret", "VARCHAR"),
                ("stripe_publishable_key", "VARCHAR"),
                ("stripe_secret_key", "VARCHAR"),
                ("stripe_webhook_secret", "VARCHAR"),
            ])

            conn.execute(text(
                "UPDATE app_settings "
                "SET stripe_mode = CASE "
                "WHEN stripe_mode IS NULL OR LOWER(TRIM(stripe_mode)) NOT IN ('test', 'live') THEN 'test' "
                "ELSE LOWER(TRIM(stripe_mode)) END"
            ))
            conn.execute(text(
                "UPDATE app_settings "
                "SET stripe_live_publishable_key = stripe_publishable_key "
                "WHERE stripe_live_publishable_key IS NULL "
                "AND stripe_publishable_key IS NOT NULL "
                "AND stripe_publishable_key LIKE 'pk_live_%'"
            ))
            conn.execute(text(
                "UPDATE app_settings "
                "SET stripe_test_publishable_key = stripe_publishable_key "
                "WHERE stripe_test_publishable_key IS NULL "
                "AND stripe_publishable_key IS NOT NULL "
                "AND stripe_publishable_key NOT LIKE 'pk_live_%'"
            ))
            conn.execute(text(
                "UPDATE app_settings "
                "SET stripe_live_secret_key = stripe_secret_key "
                "WHERE stripe_live_secret_key IS NULL "
                "AND stripe_secret_key IS NOT NULL "
                "AND stripe_secret_key LIKE 'sk_live_%'"
            ))
            conn.execute(text(
                "UPDATE app_settings "
                "SET stripe_test_secret_key = stripe_secret_key "
                "WHERE stripe_test_secret_key IS NULL "
                "AND stripe_secret_key IS NOT NULL "
                "AND stripe_secret_key NOT LIKE 'sk_live_%'"
            ))
    except Exception as exc:
        logger.exception("Best-effort app_settings Stripe migration failed: %s", exc)
