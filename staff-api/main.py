# ============================================================
# FILE: main.py
#
# PURPOSE:
#   Application entry point for the BusinessManager FastAPI staff-api.
#   Registers routers, configures CORS, and mounts the document file-operation router.
#
# FUNCTIONAL PARTS:
#   [1] Imports & Logging         — stdlib, FastAPI, and router imports; SQLAlchemy silence
#   [2] Health Filter             — suppresses /health access log noise
#   [3] CORS Middleware           — AggressiveCORSMiddleware + standard CORSMiddleware
#   [4] App Initialization        — FastAPI instance creation and CORS origin list
#   [5] Health Endpoint           — GET /health with database connectivity check
#   [6] Router Registration       — all API routers mounted under /api/v1/
#   [7] Document File Router     — mounted at its existing /api/v1/documents paths
#   [8] Entry Point               — uvicorn runner for direct execution
#
# CHANGE LOG — all modifications to this file must be recorded here:
#   Format : YYYY-MM-DD | Author | Description
#   ─────────────────────────────────────────────────────────────
#   2026-03-01 | Claude  | Added section comments and top-level documentation
#   2026-07-26 | GitHub Copilot | Expanded CORS to allow LAN Vite origins used during local network testing
#   2026-11-09 | GitHub Copilot | Redeploy staff-api and restart staff-api service
#   2026-12-07 | GitHub Copilot | Move document file endpoints into a dedicated router
# ============================================================

# ─── 1 IMPORTS & LOGGING ───────────────────────────────────────────────────────
import os
import sys
import logging
from uuid import uuid4

# Ensure the project root is on sys.path for repository-level utilities.
_this_dir = os.path.dirname(os.path.abspath(__file__))
_project_root = os.path.dirname(_this_dir)
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

# Keep SQLAlchemy logs quiet
logging.getLogger("sqlalchemy").setLevel(logging.CRITICAL)
logging.getLogger("sqlalchemy").propagate = False

from datetime import datetime
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import text
from sqlmodel import Session
import uvicorn

from routers import auth, isud, settings, email, database_connections, tasks, reports, leave_requests, payroll, payment_accounts, payment_terminals, chat, templates, features, client_cart, employee_sales_cart, portal_orders, production, assets, products, inventory_categories, document_tags, workflows, audit, financial, admin, company_registration, discount_rules, subscriptions
from routers.document_files import router as document_files_router
from database import create_db_and_tables, engine
from inventory_replenishment import run_scheduled_replenishment

# ─── 2 HEALTH LOG FILTER ───────────────────────────────────────────────────────
# Suppress noisy health check access logs while keeping other access logs
class _SuppressHealthFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
            # Filter typical uvicorn access log patterns for /health
            return "/health" not in msg
        except Exception:
            return True

logging.getLogger("uvicorn.access").addFilter(_SuppressHealthFilter())


# ─── 3 APP INITIALIZATION ──────────────────────────────────────────────────────
def _extend_allowed_origins_from_env(allowed_origins: list[str]) -> list[str]:
    env_origins = os.getenv("ALLOWED_ORIGINS", "")
    if not env_origins:
        return allowed_origins

    additional_origins = [
        origin.strip()
        for origin in env_origins.split(",")
        if origin.strip() and origin.strip() != "*"
    ]
    allowed_origins.extend(additional_origins)
    return allowed_origins


app = FastAPI(
    title="Business Management API",
    description="A comprehensive business management system API",
    version="1.0.0"
)


@app.middleware("http")
async def add_request_id(request: Request, call_next):
    """Attach a non-sensitive support reference to every API response."""
    request.state.request_id = uuid4().hex[:16]
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    return response


_inventory_scheduler: BackgroundScheduler | None = None


def _run_inventory_replenishment_job() -> None:
    try:
        with Session(engine) as session:
            generated = run_scheduled_replenishment(session)
            logging.getLogger(__name__).info(
                "Inventory replenishment schedule completed; %s draft order(s) changed.",
                generated,
            )
    except Exception:
        logging.getLogger(__name__).exception("Scheduled inventory replenishment failed.")


@app.on_event("startup")
def ensure_database_ready() -> None:
    global _inventory_scheduler
    if os.getenv("SKIP_STARTUP_DB_BOOTSTRAP", "").strip().lower() in {"1", "true", "yes", "on"}:
        return
    create_db_and_tables()
    if _inventory_scheduler is None:
        _inventory_scheduler = BackgroundScheduler(timezone="UTC")
        _inventory_scheduler.add_job(
            _run_inventory_replenishment_job,
            "interval",
            hours=1,
            id="inventory-replenishment",
            next_run_time=datetime.utcnow(),
            max_instances=1,
            coalesce=True,
        )
        _inventory_scheduler.start()


@app.on_event("shutdown")
def stop_background_jobs() -> None:
    global _inventory_scheduler
    if _inventory_scheduler and _inventory_scheduler.running:
        _inventory_scheduler.shutdown(wait=False)
    _inventory_scheduler = None

# Configure CORS with explicit production domains
@app.get("/health", include_in_schema=False)
def health():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception as exc:
        logging.getLogger(__name__).exception("Staff API health check failed.")
        raise HTTPException(status_code=503, detail="Staff API database is unavailable.") from exc
    return {"status": "ok", "service": "staff-api"}


allowed_origins = [
    # Production domains
    "https://vadpivi.com",
    "https://www.vadpivi.com",
    "https://app.vadpivi.com",
    "https://clients.vadpivi.com",
    "https://register.vadpivi.com",
    "https://api.vadpivi.com",
    # Local development
    "http://localhost:5173",
    "https://localhost:5173",
    "https://vite.localhost:5173",
    "https://localhost:5174",
    "http://localhost:5174",
    # Network access
    "https://192.168.4.118:5173",
    "http://192.168.4.118:5173",
    "https://192.168.4.118:5174",
    "http://192.168.4.118:5174",
    "https://192.168.4.23:5173",
    "http://192.168.4.23:5173",
    "https://192.168.4.23:5174",
    "http://192.168.4.23:5174",
    # company-portal portal — local dev
    "http://localhost:5175",
]

# Add any additional origins from environment variable
allowed_origins = _extend_allowed_origins_from_env(allowed_origins)

print(f"CORS ALLOWED ORIGINS: {allowed_origins}")

# Includes: production vadpivi domains + LAN/private hosts (with or without explicit port).
allowed_origin_regex = (
    r"^https://([a-zA-Z0-9-]+\.)?vadpivi\.com$"
    r"|^https?://localhost(?::\d+)?$"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_origin_regex=allowed_origin_regex,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept"],
    expose_headers=["Content-Disposition"],
)

# ─── 6 ROUTER REGISTRATION ─────────────────────────────────────────────────────
# Include routers; document metadata/category CRUD remains in isud.
app.include_router(auth.router, prefix="/api/v1/auth", tags=["authentication"])
app.include_router(isud.router, prefix="/api/v1/isud", tags=["isud"])
app.include_router(settings.router, prefix="/api/v1/settings", tags=["settings"])
app.include_router(email.router, prefix="/api/v1/email", tags=["email"])
app.include_router(database_connections.router, prefix="/api/v1", tags=["database-connections"])
app.include_router(tasks.router, prefix="/api/v1", tags=["tasks"])
app.include_router(reports.router, prefix="/api/v1", tags=["reports"])
app.include_router(leave_requests.router, prefix="/api/v1", tags=["leave-requests"])
app.include_router(payroll.router, prefix="/api/v1", tags=["payroll"])
app.include_router(payment_accounts.router, prefix="/api/v1", tags=["payment-accounts"])
app.include_router(payment_terminals.router, prefix="/api/v1", tags=["payment-terminals"])
app.include_router(chat.router, prefix="/api/v1", tags=["chat"])
app.include_router(templates.router, prefix="/api/v1", tags=["templates"])
app.include_router(features.router, prefix="/api/v1", tags=["features"])
app.include_router(client_cart.router, prefix="/api/v1", tags=["client-cart"])
app.include_router(employee_sales_cart.router, prefix="/api/v1", tags=["employee-sales-cart"])
app.include_router(portal_orders.router, prefix="/api/v1", tags=["portal-orders"])
app.include_router(production.router, prefix="/api/v1", tags=["production"])
app.include_router(assets.router, prefix="/api/v1", tags=["assets"])
app.include_router(admin.router, prefix="/api/v1/admin", tags=["admin"])
app.include_router(products.router, prefix="/api/v1", tags=["products"])
app.include_router(inventory_categories.router, prefix="/api/v1", tags=["inventory-categories"])
app.include_router(document_tags.router, prefix="/api/v1", tags=["document-tags"])
app.include_router(workflows.router, prefix="/api/v1", tags=["workflows"])
app.include_router(audit.router, prefix="/api/v1", tags=["audit"])
app.include_router(financial.router, prefix="/api/v1", tags=["financial"])
app.include_router(discount_rules.router, prefix="/api/v1", tags=["discount-rules"])
app.include_router(company_registration.router, prefix="/api/v1", tags=["company-registration"])
app.include_router(subscriptions.router, prefix="/api/v1", tags=["subscription-requests"])

# Compatibility alias for pending-orders count (mounted under /api/v1/settings)
@app.get("/api/v1/pending-orders/count", include_in_schema=False)
def redirect_pending_orders_count(request: Request):
    from fastapi.responses import RedirectResponse
    query = request.url.query
    target = f"/api/v1/settings/pending-orders/count{f'?{query}' if query else ''}"
    return RedirectResponse(url=target, status_code=307)

app.include_router(document_files_router)

# ─── 8 ENTRY POINT ─────────────────────────────────────────────────────────────
if __name__ == "__main__":
    port = int(os.getenv("PORT", "8000"))
    host = os.getenv("HOST", "0.0.0.0")
    uvicorn.run(app, host=host, port=port)
# Reload trigger Sat, Jan 31, 2026 12:37:03 PM
# Reload trigger
