# ============================================================
# FILE: isud.py
#
# PURPOSE:
#   Provides a single generic CRUD router mounted at
#   `/api/v1/isud/{table_name}` that dynamically dispatches Insert,
#   Select, Update, and Delete operations against any SQLModel table
#   without needing a dedicated router per model. Inventory-image routes
#   are registered from their dedicated router, alongside sync-check helpers
#   used by the frontend cache layer.
#
# FUNCTIONAL PARTS:
#   [1]  Imports                        — stdlib, third-party, and local imports
#   [2]  Constants                      — upload path and generic entity policy
#   [3]  Read Schema Map                — READ_SCHEMA_MAP dict mapping table names
#                                         to their Pydantic read schemas
#   [4]  Serialization Helpers          — _serialize_record, _serialize_records
#   [5]  Model Discovery / Mapping      — _MODEL_MAPPING_CACHE, _build_model_mapping,
#                                         get_model_mapping, get_model_class
#   [6]  Router Definition              — APIRouter instantiation
#   [7]  Filter Coercion Helper         — _coerce_filter_value
#   [8]  Insert Endpoints               — POST /{table_name}/insert (multipart/JSON),
#                                         POST /{table_name} (JSON-only)
#   [9]  Update Endpoints               — PUT /{table_name}/{id}, PUT /{table_name}
#  [10]  Special Endpoints              — GET /inventory/locations,
#                                         GET /{table_name}/sync
#  [11]  Select Endpoints (GET)         — GET /{table_name}, GET /{table_name}/{id}
#  [12]  Delete Endpoint                — DELETE /{table_name}/{id}
#
# CHANGE LOG — all modifications to this file must be recorded here:
#   Format : YYYY-MM-DD | Author | Description
#   ─────────────────────────────────────────────────────────────
#   2026-03-01 | Claude  | Added section comments and top-level documentation
#   2026-03-17 | GitHub Copilot | Fixed inventory image upload compatibility with legacy check constraints
#   2026-06-11 | GitHub Copilot | Auto-create default asset unit on ASSET inventory insert; honor provided asset_units when supplied
#   2026-07-25 | GitHub Copilot | Aligned schedule payment update behavior with schedule write access
#   2026-07-26 | GitHub Copilot | Added manager-gated schedule refund initiation endpoint and protected schedule paid-state transitions
#   2026-09-02 | GitHub Copilot | Scoped schedule list reads to own/attended appointments unless view-all access is granted
#   2026-09-11 | GitHub Copilot | Made schedule-linked sales idempotent and rejected duplicate payment rows/items
#   2026-11-20 | GitHub Copilot | Protected verified contact email state from generic CRUD updates
#   2026-11-24 | GitHub Copilot | Deduct linked products as well as resources for service sales
#   2026-11-26 | GitHub Copilot | Generate and reconcile appointment tasks from service rules
# ============================================================

# ─── [1] IMPORTS ───────────────────────────────────────────────────────────────
import os
import inspect
import logging
import json
import math
from datetime import datetime
from urllib.parse import urlparse
from typing import Type, Dict, Any, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile, Header
from starlette.datastructures import UploadFile as StarletteUploadFile
from sqlalchemy.orm import Session
from sqlalchemy import and_, or_, func, text
from sqlmodel import SQLModel, select as sql_select
import stripe

from database import get_session
from file_storage import UPLOAD_DIR
from email_delivery import EmailDeliveryError, send_email
from infrastructure.document_storage import (
    add_document_blob,
    delete_document_file,
    store_document_upload,
)
from inventory_sales import consume_sale_transaction_inventory as _consume_sale_transaction_inventory
from models import *
from routers.auth import SECRET_KEY, get_current_user, get_current_company_id, get_user_permissions_list, has_page_permission
from routers.inventory_images import router as inventory_images_router
from routers.inventory_stock_adjustments import (
    _require_stock_adjustment_permission,
    adjust_inventory_stock,
    router as inventory_stock_adjustments_router,
)
from inventory_costing import (
    add_inventory_cost_layer,
    consume_inventory_fifo,
    create_opening_stock_layer,
    fallback_unit_cost,
)
from service_task_automation import (
    normalize_service_task_automation,
    sync_service_automation_tasks,
)
from service_appointments import (
    consume_schedule_service_resources,
    release_schedule_assets,
    reserve_schedule_assets,
)

# ─── [2] CONSTANTS ─────────────────────────────────────────────────────────────
# Tables without company_id (system tables, never filter by company)
SYSTEM_TABLES = {"company", "database_connection", "document_blob", "schema_migration"}
logger = logging.getLogger(__name__)


def _guard_managed_inventory_table(model_class: Type[SQLModel]) -> None:
    if model_class in {InventoryCostLayer, InventoryCostConsumption, InventoryStockAdjustment}:
        raise HTTPException(
            status_code=403,
            detail="Inventory cost and adjustment records are managed by dedicated stock workflows.",
        )


def _render_html_template(template_html: str, variables: dict[str, Any]) -> str:
    html = template_html or ""
    for key, value in variables.items():
        html = html.replace("{{" + key + "}}", str(value if value is not None else ""))
    return html


def _sanitize_contact_verification_fields(model_class: Type[SQLModel], record_data: Dict[str, Any]) -> None:
    if model_class in {Client, Supplier}:
        for field in (
            "email_verified",
            "email_verification_code_hash",
            "email_verification_expires_at",
            "email_verification_sent_at",
            "email_verification_attempts",
        ):
            record_data.pop(field, None)


def _reset_contact_verification_if_email_changed(record, record_data: Dict[str, Any]) -> None:
    if not isinstance(record, (Client, Supplier)) or "email" not in record_data:
        return
    old_email = (getattr(record, "email", None) or "").strip().lower()
    new_email = (record_data.get("email") or "").strip().lower()
    if old_email == new_email:
        return
    record.email_verified = False
    record.email_verification_code_hash = None
    record.email_verification_expires_at = None
    record.email_verification_sent_at = None
    record.email_verification_attempts = 0


def _send_sale_receipt_email(session: Session, sale: SaleTransaction) -> bool:
    if not sale.client_id:
        return False

    client = session.get(Client, sale.client_id)
    recipient = (getattr(client, "email", None) or "").strip() if client else ""
    if not recipient:
        return False

    company_settings = session.exec(
        sql_select(AppSettings).where(AppSettings.company_id == (sale.company_id or ""))
    ).first()
    if not company_settings or not company_settings.sending_email or not company_settings.sending_email_verified:
        logger.info("Skipping receipt email: the company sending email is not configured and verified.")
        return False
    if company_settings.require_client_email_verification_before_send and not client.email_verified:
        logger.info("Skipping receipt email: the client email is not verified.")
        return False

    company = session.exec(
        sql_select(Company).where(Company.company_id == (sale.company_id or ""))
    ).first()
    sender_user = session.get(User, sale.employee_id) if sale.employee_id else None
    items = session.exec(
        sql_select(SaleTransactionItem).where(SaleTransactionItem.sale_transaction_id == sale.id)
    ).all()

    receipt_templates = session.exec(
        sql_select(DocumentTemplate)
        .where(DocumentTemplate.is_active == True)
        .where(DocumentTemplate.template_type == "receipt")
        .where(
            or_(
                DocumentTemplate.company_id == (sale.company_id or ""),
                DocumentTemplate.is_standard == True,
            )
        )
        .order_by(DocumentTemplate.updated_at.desc())
    ).all()

    selected_template = None
    for tpl in receipt_templates:
        if not getattr(tpl, "is_standard", False):
            selected_template = tpl
            break
    if selected_template is None and receipt_templates:
        selected_template = receipt_templates[0]

    company_name = (getattr(company, "name", None) or "BusinessManager").strip()
    company_email = (getattr(company, "company_email", None) or "").strip()
    company_phone = (getattr(company, "company_phone", None) or "").strip()
    client_name = (getattr(client, "name", None) or "Client").strip()
    invoice_date = (sale.created_at or datetime.utcnow()).strftime("%Y-%m-%d %H:%M")

    item_rows = "".join(
        [
            f"<tr><td>{(it.item_name or '')}</td><td style='text-align:right'>{int(it.quantity or 1)}</td><td style='text-align:right'>${float(it.unit_price or 0):.2f}</td><td style='text-align:right'>${float(it.line_total or 0):.2f}</td></tr>"
            for it in items
        ]
    )
    if not item_rows:
        item_rows = "<tr><td colspan='4'>No line items recorded.</td></tr>"

    items_table = (
        "<table style='width:100%;border-collapse:collapse' border='1' cellpadding='6'>"
        "<thead><tr><th align='left'>Item</th><th align='right'>Qty</th><th align='right'>Unit</th><th align='right'>Total</th></tr></thead>"
        f"<tbody>{item_rows}</tbody></table>"
    )

    variables = {
        "invoice.date": invoice_date,
        "invoice.number": str(sale.id),
        "invoice.items": items_table,
        "invoice.subtotal": f"${float(sale.subtotal or 0):.2f}",
        "invoice.tax": f"${float(sale.tax_amount or 0):.2f}",
        "invoice.total": f"${float(sale.total or 0):.2f}",
        "invoice.payment_method": str(sale.payment_method or "card").replace("_", " ").title(),
        "client.name": client_name,
        "client.email": recipient,
        "company.name": company_name,
        "company.email": company_email,
        "company.phone": company_phone,
        "sender.first_name": getattr(sender_user, "first_name", "") if sender_user else "",
        "sender.last_name": getattr(sender_user, "last_name", "") if sender_user else "",
    }

    default_html = (
        f"<p>Hi {client_name},</p>"
        f"<p>Your payment has been confirmed for sale <strong>{sale.id}</strong>.</p>"
        f"{items_table}"
        f"<p><strong>Total Paid:</strong> ${float(sale.total or 0):.2f}</p>"
        f"<p>Thank you,<br>{company_name}</p>"
    )
    html_body = _render_html_template(getattr(selected_template, "content", "") or default_html, variables)
    text_body = (
        f"Hi {client_name},\n\n"
        f"Your payment has been confirmed for sale {sale.id}.\n"
        f"Total paid: ${float(sale.total or 0):.2f}\n\n"
        f"Thank you,\n{company_name}"
    )
    subject = f"Payment receipt from {company_name}"

    try:
        send_email(
            recipient=recipient,
            subject=subject,
            text_body=text_body,
            html_body=html_body,
            reply_to=company_settings.sending_email,
        )
        return True
    except EmailDeliveryError:
        logger.exception("Failed to send POS receipt via SMTP")
        return False


def _sale_is_paid(session: Session, sale_transaction_id) -> bool:
    sale = session.get(SaleTransaction, sale_transaction_id)
    return bool(getattr(sale, "paid_at", None)) if sale else False




def _apply_schedule_execution(session: Session, schedule: Schedule, company_id: str) -> list[dict]:
    if str(schedule.status or "").lower() in {"scheduled", "confirmed"}:
        reserve_schedule_assets(session, schedule, company_id)
        return []

    release_schedule_assets(session, schedule.id)
    if str(schedule.status or "").lower() == "completed":
        return consume_schedule_service_resources(session, schedule, company_id)
    return []


def _get_company_stripe_settings(session: Session, company_id: str | None) -> dict:
    if not company_id:
        return {
            "enabled": False,
            "mode": "test",
            "secret_key": None,
            "webhook_secret": None,
            "webhook_secrets": [],
        }

    settings = session.exec(
        sql_select(AppSettings).where(AppSettings.company_id == company_id)
    ).first()

    mode = str(getattr(settings, "stripe_mode", "test") or "test").strip().lower() if settings else "test"
    mode = "live" if mode == "live" else "test"

    def _clean(value: Any) -> str:
        return (str(value).strip() if value is not None else "")

    legacy_secret = _clean(getattr(settings, "stripe_secret_key", None)) if settings else ""
    legacy_webhook = _clean(getattr(settings, "stripe_webhook_secret", None)) if settings else ""
    test_secret = _clean(getattr(settings, "stripe_test_secret_key", None)) if settings else ""
    live_secret = _clean(getattr(settings, "stripe_live_secret_key", None)) if settings else ""
    test_webhook = _clean(getattr(settings, "stripe_test_webhook_secret", None)) if settings else ""
    live_webhook = _clean(getattr(settings, "stripe_live_webhook_secret", None)) if settings else ""
    has_env_specific = any([test_secret, live_secret, test_webhook, live_webhook])

    active_secret = live_secret if mode == "live" else test_secret
    if not active_secret and not has_env_specific:
        active_secret = legacy_secret

    active_webhook = live_webhook if mode == "live" else test_webhook
    if not active_webhook and not has_env_specific:
        active_webhook = legacy_webhook

    webhook_secrets = [s for s in [active_webhook, test_webhook, live_webhook, legacy_webhook] if s]

    return {
        "enabled": bool(getattr(settings, "stripe_enabled", False)) if settings else False,
        "mode": mode,
        "secret_key": active_secret or None,
        "webhook_secret": active_webhook or None,
        "webhook_secrets": list(dict.fromkeys(webhook_secrets)),
    }


def _resolve_stripe_checkout_base_url(request: Request) -> str:
    configured = os.getenv("APP_WEB_URL", "https://app.vadpivi.com").rstrip("/")
    allowed = {
        configured,
        "https://app.vadpivi.com",
        "https://vadpivi.com",
        "http://localhost:5173",
        "http://localhost:5174",
    }
    origin = (request.headers.get("origin") or "").strip().rstrip("/")
    return origin if origin in allowed else configured


def _create_sale_checkout_session(record: SQLModel, request: Request, session: Session) -> tuple[str, str | None]:
    stripe_cfg = _get_company_stripe_settings(session, getattr(record, "company_id", None))
    if not stripe_cfg["enabled"] or not stripe_cfg["secret_key"]:
        return "", None

    stripe.api_key = stripe_cfg["secret_key"]
    base_url = _resolve_stripe_checkout_base_url(request)
    payment_method = str(getattr(record, "payment_method", "") or "").strip().lower()

    # Only card/tap-to-pay paths use Stripe; cash remains fully offline.
    if payment_method not in {"card", "card_scan", "tap_pay", "tap_to_pay"}:
        return "", None

    amount = max(0.5, float(getattr(record, "total", 0) or 0))
    sale_id = str(getattr(record, "id", ""))
    company_id = str(getattr(record, "company_id", "") or "")

    session_obj = stripe.checkout.Session.create(
        mode="payment",
        payment_method_types=["card"],
        line_items=[
            {
                "price_data": {
                    "currency": "usd",
                    "product_data": {"name": f"Sale {sale_id[:8] or ''}".strip()},
                    "unit_amount": int(round(amount * 100)),
                },
                "quantity": 1,
            }
        ],
        client_reference_id=sale_id,
        metadata={
            "sale_transaction_id": sale_id,
            "company_id": company_id,
        },
        success_url=f"{base_url}/sales?payment=success&sale_id={sale_id}&session_id={{CHECKOUT_SESSION_ID}}",
        cancel_url=f"{base_url}/sales?payment=cancelled&sale_id={sale_id}",
    )
    return session_obj.get("url") or "", session_obj.get("id")


def _construct_stripe_event(payload: bytes, stripe_signature: str | None, session: Session):
    if not stripe_signature:
        raise HTTPException(status_code=400, detail="Missing Stripe signature header.")

    secrets: list[str] = []
    settings_rows = session.exec(sql_select(AppSettings)).all()
    for row in settings_rows:
        mode = str(getattr(row, "stripe_mode", "test") or "test").strip().lower()
        mode = "live" if mode == "live" else "test"
        candidates = [
            (getattr(row, "stripe_live_webhook_secret", None) or "").strip(),
            (getattr(row, "stripe_test_webhook_secret", None) or "").strip(),
            (getattr(row, "stripe_webhook_secret", None) or "").strip(),
        ]
        if mode == "live":
            candidates = [candidates[0], candidates[2], candidates[1]]
        else:
            candidates = [candidates[1], candidates[2], candidates[0]]

        for secret in candidates:
            if secret and secret not in secrets:
                secrets.append(secret)

    env_secret = (os.getenv("STRIPE_WEBHOOK_SECRET", "") or "").strip()
    if env_secret and env_secret not in secrets:
        secrets.append(env_secret)

    for secret in secrets:
        try:
            return stripe.Webhook.construct_event(payload, stripe_signature, secret)
        except stripe.SignatureVerificationError:
            continue
        except Exception:
            continue

    raise HTTPException(status_code=400, detail="Invalid webhook signature.")


def _normalize_inventory_cost_fields(record_data: Dict[str, Any], apply_default_purchase_date: bool = False) -> None:
    """Normalize inventory cost fields so reports can rely on consistent semantics."""
    raw_cost_type = str(record_data.get("cost_type") or "one_time").strip().lower()
    record_data["cost_type"] = "recurring" if raw_cost_type in {"recurring", "rental", "rent", "lease", "monthly"} else "one_time"

    if apply_default_purchase_date and not record_data.get("date_of_purchase"):
        record_data["date_of_purchase"] = datetime.utcnow()


def _normalize_asset_units_payload(asset_units: Any) -> list[Dict[str, Any]]:
    """Normalize optional asset_units payload for inventory creation."""
    if asset_units is None:
        return []
    if not isinstance(asset_units, list):
        raise HTTPException(status_code=400, detail="asset_units must be an array")

    normalized: list[Dict[str, Any]] = []
    for i, unit in enumerate(asset_units):
        if not isinstance(unit, dict):
            raise HTTPException(status_code=400, detail=f"asset_units[{i}] must be an object")

        state = str(unit.get("state") or "available").strip().lower()
        if state not in ASSET_UNIT_STATES:
            raise HTTPException(status_code=400, detail=f"asset_units[{i}].state must be one of: {sorted(ASSET_UNIT_STATES)}")

        employee_id = unit.get("employee_id")
        if isinstance(employee_id, str):
            employee_id = employee_id.strip() or None
            if employee_id:
                try:
                    employee_id = UUID(employee_id)
                except ValueError:
                    raise HTTPException(status_code=400, detail=f"asset_units[{i}].employee_id must be a valid UUID")
        elif employee_id is not None and not isinstance(employee_id, UUID):
            raise HTTPException(status_code=400, detail=f"asset_units[{i}].employee_id must be a valid UUID")

        normalized.append({
            "label": unit.get("label") or None,
            "employee_id": employee_id,
            "state": state,
            "notes": unit.get("notes") or None,
        })

    return normalized


def _validate_asset_unit_employee_assignment(session: Session, employee_id: Optional[UUID], company_id: str) -> None:
    if employee_id is None:
        return
    employee = session.get(User, employee_id)
    if not employee or employee.company_id != company_id:
        raise HTTPException(status_code=400, detail="Assigned employee is invalid for this company")


def _validate_inventory_purchase_details(record_data: Dict[str, Any]) -> None:
    if "purchase_unit" in record_data:
        purchase_unit = str(record_data.get("purchase_unit") or "").strip()
        if not purchase_unit or len(purchase_unit) > 80:
            raise HTTPException(status_code=400, detail="Purchase unit is required and must be 80 characters or fewer")
        record_data["purchase_unit"] = purchase_unit

    if "units_per_purchase_unit" in record_data:
        try:
            units_per_purchase_unit = float(record_data["units_per_purchase_unit"])
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="Units per purchase unit must be a positive whole number")
        if (
            not math.isfinite(units_per_purchase_unit)
            or units_per_purchase_unit < 1
            or not units_per_purchase_unit.is_integer()
        ):
            raise HTTPException(status_code=400, detail="Units per purchase unit must be a positive whole number")
        record_data["units_per_purchase_unit"] = int(units_per_purchase_unit)


def _create_initial_asset_units_for_inventory(
    session: Session,
    inventory_record: Inventory,
    company_id: str,
    provided_units: Any,
) -> None:
    """Create supplied units, or one default unit, for newly created ASSET items."""
    units = _normalize_asset_units_payload(provided_units)
    if not units:
        units = [{"label": "Unit 1", "employee_id": None, "state": "available", "notes": None}]

    for unit in units:
        _validate_asset_unit_employee_assignment(session, unit["employee_id"], company_id)
        session.add(
            AssetUnit(
                inventory_id=inventory_record.id,
                label=unit["label"],
                employee_id=unit["employee_id"],
                state=unit["state"],
                notes=unit["notes"],
                company_id=company_id,
            )
        )

    # Quantity for ASSET should reflect number of concrete units.
    inventory_record.quantity = len(units)
    session.add(inventory_record)


def _resolve_permission_pages(table_name: str, action: str = "read") -> set[str]:
    """Return candidate permission page names for a table endpoint."""
    base = (table_name or "").strip().lower()
    pages = {base}
    if base.endswith("s"):
        pages.add(base[:-1])
    else:
        pages.add(f"{base}s")
    if base in {"user", "users"}:
        pages.add("employees")
    if base in {"leave_request", "leave_requests"}:
        pages.add("leave")
    if base in {"sale_transaction", "sale_transactions", "sale_transaction_item", "sale_transaction_items", "discount_rule", "discount_rules"}:
        pages.add("sales")
    if base in {"membership", "memberships", "client_membership", "client_memberships"}:
        pages.add("clients")
        pages.add("sales")
    if base in {"document_template", "document_templates"}:
        pages.add("templates")
        pages.add("documents")
    if base in {"insurance_plan", "insurance_plans"}:
        pages.add("insurance")
        pages.add("employees")
    if base in {"app_settings", "settings"}:
        pages.add("settings")
    if base in {"client_status", "client_statuses"}:
        pages.add("clients")
    if base in {"employee_status", "employee_statuses"}:
        pages.add("employees")
    if base in {"document_status", "document_statuses", "document_category", "document_categories", "document_tag", "document_tags"}:
        pages.add("documents")
    if base in {"supplier", "suppliers", "supplier_product", "supplier_products", "supplier_order", "supplier_orders"}:
        pages.add("suppliers")
        if action == "read":
            pages.add("inventory")
    if base in {"service_resource", "service_resources", "service_asset", "service_assets", "service_employee", "service_employees", "service_location", "service_locations", "service_recipe", "service_recipes"}:
        pages.add("services")
    if base in {"inventory_feature", "inventory_features", "descriptive_feature", "descriptive_features", "feature_option", "feature_options", "inventory_feature_option_data"}:
        pages.add("inventory")
        if action == "read":
            pages.add("sales")

    # Read-only cross-workflow resolution:
    # Cashiers (sales) and schedulers (schedule) must be able to view services, inventory, and clients.
    if action == "read":
        if base in {"service", "services"}:
            pages.add("sales")
            pages.add("schedule")
        if base in {"inventory", "item", "items"}:
            pages.add("sales")
        if base in {"client", "clients"}:
            pages.add("sales")
            pages.add("schedule")

    return {p for p in pages if p}


def _require_isud_permission(
    current_user: User,
    session: Session,
    table_name: str,
    action: str,
) -> None:
    """Require page permission for non-admin users on generic ISUD endpoints."""
    for page in _resolve_permission_pages(table_name, action):
        if has_page_permission(current_user, session, page, action):
            return

    raise HTTPException(status_code=403, detail=f"Missing permission: {table_name}:{action}")

# ─── [3] READ SCHEMA MAP (CONSTANTS) ──────────────────────────────────────────
# Mapping of table names to their safe Read schemas (to avoid relationship serialization issues)
READ_SCHEMA_MAP = {
    'client': ClientRead,
    'clients': ClientRead,
    'membership': MembershipRead,
    'memberships': MembershipRead,
    'client_membership': ClientMembershipRead,
    'client_memberships': ClientMembershipRead,
    'inventory': InventoryRead,
    'service': ServiceRead,
    'services': ServiceRead,
    'user': UserRead,
    'users': UserRead,
    'schedule': ScheduleRead,
    'schedules': ScheduleRead,
    'schedule_attendee': ScheduleAttendeeRead,
    'schedule_attendees': ScheduleAttendeeRead,
    'document': DocumentRead,
    'documents': DocumentRead,
    'role': RoleRead,
    'roles': RoleRead,
    'role_permission': RolePermissionRead,
    'role_permissions': RolePermissionRead,
    'user_permission': UserPermissionRead,
    'user_permissions': UserPermissionRead,
    'app_settings': AppSettingsRead,
    'inventory_image': InventoryImageRead,
    'inventory_images': InventoryImageRead,
    'database_connection': DatabaseConnectionRead,
    'database_connections': DatabaseConnectionRead,
    'department': DepartmentRead,
    'departments': DepartmentRead,
    'supplier': SupplierRead,
    'suppliers': SupplierRead,
    'attendance': AttendanceRead,
    'insurance_plan': InsurancePlanRead,
    'insurance_plans': InsurancePlanRead,
    'leave_request': LeaveRequestRead,
    'leave_requests': LeaveRequestRead,
    'onboarding_request': OnboardingRequestRead,
    'onboarding_requests': OnboardingRequestRead,
    'offboarding_request': OffboardingRequestRead,
    'offboarding_requests': OffboardingRequestRead,
    'sale_transaction': SaleTransactionRead,
    'sale_transactions': SaleTransactionRead,
    'sale_transaction_item': SaleTransactionItemRead,
    'sale_transaction_items': SaleTransactionItemRead,
    'service_resource': ServiceResourceRead,
    'service_resources': ServiceResourceRead,
    'service_asset': ServiceAssetRead,
    'service_assets': ServiceAssetRead,
    'service_employee': ServiceEmployeeRead,
    'service_employees': ServiceEmployeeRead,
    'service_location': ServiceLocationRead,
    'service_locations': ServiceLocationRead,
    'service_recipe': ServiceRecipeRead,
    'service_recipes': ServiceRecipeRead,
    'product_resource': ProductResourceRead,
    'product_resources': ProductResourceRead,
    'product_asset': ProductAssetRead,
    'product_assets': ProductAssetRead,
    'product_location': ProductLocationRead,
    'product_locations': ProductLocationRead,
    'bundle_component': BundleComponentRead,
    'bundle_components': BundleComponentRead,
    'mix_config': MixConfigRead,
    'mix_component': MixComponentRead,
    'mix_components': MixComponentRead,
    'discount_rule': DiscountRuleRead,
    'discount_rules': DiscountRuleRead,
    'client_order': ClientOrderRead,
    'client_orders': ClientOrderRead,
    'client_order_item': ClientOrderItemRead,
    'client_order_items': ClientOrderItemRead,
}

# ─── [4] SERIALIZATION HELPERS ────────────────────────────────────────────────
def _client_membership_payload(record, client_memberships, membership_lookup):
    """Build membership_ids/names for one client from preloaded link rows."""
    selected_ids = []
    selected_names = []
    for link in client_memberships:
        selected_ids.append(link.membership_id)
        membership = membership_lookup.get(link.membership_id)
        if membership:
            selected_names.append(membership.name)
    return selected_ids, selected_names


def _serialize_clients_batch(records, session):
    """
    Serialize many clients with batched membership lookups.
    Avoids N+1 queries (per-client membership reload was timing out list GET /isud/clients).
    """
    if not records:
        return []

    read_schema = READ_SCHEMA_MAP.get("clients")
    if not read_schema:
        return [_serialize_record(record, "clients", session) for record in records]

    client_ids = [record.id for record in records]
    company_id = getattr(records[0], "company_id", None)

    cm_stmt = sql_select(ClientMembership).where(ClientMembership.client_id.in_(client_ids))
    memberships_stmt = sql_select(Membership)
    if company_id:
        cm_stmt = cm_stmt.where(ClientMembership.company_id == company_id)
        memberships_stmt = memberships_stmt.where(Membership.company_id == company_id)

    all_links = session.exec(cm_stmt).all()
    membership_rows = session.exec(memberships_stmt).all()
    membership_lookup = {m.id: m for m in membership_rows}

    links_by_client: Dict[UUID, list] = {}
    for link in all_links:
        links_by_client.setdefault(link.client_id, []).append(link)

    results = []
    for record in records:
        try:
            record_dict = record.model_dump() if hasattr(record, "model_dump") else record.__dict__.copy()
            selected_ids, selected_names = _client_membership_payload(
                record, links_by_client.get(record.id, []), membership_lookup
            )
            record_dict["membership_ids"] = selected_ids
            record_dict["membership_names"] = selected_names
            validated = read_schema.model_validate(record_dict)
            if hasattr(validated, "model_dump"):
                results.append(validated.model_dump(mode="json"))
            else:
                results.append(validated)
        except Exception as e:
            print(f"Warning: Failed to serialize client {getattr(record, 'id', 'unknown')}: {e}")
            results.append(_serialize_record(record, "clients", session))
    return results


def _serialize_record(record, table_name: str, session=None):
    """Serialize a record using the appropriate Read schema if available."""
    if record is None:
        return None
        
    read_schema = READ_SCHEMA_MAP.get(table_name.lower())
    if read_schema:
        if table_name.lower() in ['client', 'clients'] and session:
            try:
                record_dict = record.model_dump() if hasattr(record, 'model_dump') else record.__dict__.copy()
                cm_stmt = sql_select(ClientMembership).where(ClientMembership.client_id == record.id)
                if getattr(record, 'company_id', None):
                    cm_stmt = cm_stmt.where(ClientMembership.company_id == record.company_id)
                client_memberships = session.exec(cm_stmt).all()

                memberships_stmt = sql_select(Membership)
                if getattr(record, 'company_id', None):
                    memberships_stmt = memberships_stmt.where(Membership.company_id == record.company_id)
                membership_lookup = {m.id: m for m in session.exec(memberships_stmt).all()}

                selected_ids, selected_names = _client_membership_payload(
                    record, client_memberships, membership_lookup
                )
                record_dict['membership_ids'] = selected_ids
                record_dict['membership_names'] = selected_names

                validated = read_schema.model_validate(record_dict)
                if hasattr(validated, 'model_dump'):
                    return validated.model_dump(mode='json')
                return validated
            except Exception as e:
                print(f"Warning: Failed to include client memberships for client {getattr(record, 'id', 'unknown')}: {e}")

        # Special handling for inventory to include images
        if table_name.lower() in ['inventory'] and session:
            try:
                # Load images for this inventory item
                images_stmt = sql_select(InventoryImage).where(
                    InventoryImage.inventory_id == record.id
                ).order_by(InventoryImage.sort_order)
                images = session.exec(images_stmt).all()

                # Convert record to dict and add images
                record_dict = record.model_dump() if hasattr(record, 'model_dump') else record.__dict__.copy()
                record_dict['images'] = [
                    _image_to_read(img).model_dump(mode='json')
                    for img in images
                ]

                # Resolve supplier name from the FK
                if record.supplier_id:
                    supplier = session.get(Supplier, record.supplier_id)
                    record_dict['supplier_name'] = supplier.name if supplier else None
                else:
                    record_dict['supplier_name'] = None

                # Create and return the read schema instance
                validated = read_schema.model_validate(record_dict)
                if hasattr(validated, 'model_dump'):
                    return validated.model_dump(mode='json')
                return validated
            except Exception as e:
                # Fallback to basic serialization if image loading fails
                print(f"Warning: Failed to load images for inventory {record.id}: {e}")
        
        # Use from_orm_safe if available (for custom conversion logic)
        if hasattr(read_schema, 'from_orm_safe'):
            result = read_schema.from_orm_safe(record)
            # Convert to dict if it's a SQLModel instance
            if hasattr(result, 'model_dump'):
                return result.model_dump(mode='json')
            return result
        # Otherwise use model_validate with from_attributes
        try:
            validated = read_schema.model_validate(record)
            # CRITICAL: Convert to dict so all fields are included and relationships excluded
            if hasattr(validated, 'model_dump'):
                return validated.model_dump(mode='json')
            return validated
        except Exception as e:
            # Fallback: use model_dump directly with relationship exclusion
            if hasattr(record, 'model_dump'):
                return record.model_dump(mode='json', exclude={'supplier', 'inventory_items', 'schedules'})
            raise
    
    # No schema - use model_dump directly with relationship exclusion
    if hasattr(record, 'model_dump'):
        return record.model_dump(mode='json', exclude={'supplier', 'inventory_items', 'schedules'})
    return record

def _serialize_records(records, table_name: str, session=None):
    """Serialize multiple records using the appropriate Read schema."""
    if not records:
        return []

    if table_name.lower() in ("client", "clients") and session:
        return _serialize_clients_batch(records, session)

    # Special handling for inventory to include images
    if table_name.lower() in ['inventory'] and session:
        return [_serialize_record(record, table_name, session) for record in records]
        
    read_schema = READ_SCHEMA_MAP.get(table_name.lower())
    if read_schema:
        if hasattr(read_schema, 'from_orm_safe'):
            results = [read_schema.from_orm_safe(r) for r in records]
            return [(r.model_dump(mode='json') if hasattr(r, 'model_dump') else r) for r in results]
        try:
            validated_list = [read_schema.model_validate(r) for r in records]
            return [(v.model_dump(mode='json') if hasattr(v, 'model_dump') else v) for v in validated_list]
        except Exception:
            return [(r.model_dump(mode='json', exclude={'supplier', 'inventory_items', 'schedules'}) if hasattr(r, 'model_dump') else r) for r in records]
    
    # No schema - use model_dump directly with relationship exclusion
    return [(r.model_dump(mode='json', exclude={'supplier', 'inventory_items', 'schedules'}) if hasattr(r, 'model_dump') else r) for r in records]

# ─── [5] MODEL DISCOVERY / MAPPING HELPERS ────────────────────────────────────
# In-memory cache for model mapping
_MODEL_MAPPING_CACHE: Optional[Dict[str, Type[SQLModel]]] = None

def _build_model_mapping() -> Dict[str, Type[SQLModel]]:
    """Dynamically discover all SQLModel table classes from models module."""
    mapping = {}
    
    # Get all classes from the models module
    models_module = __import__('models', fromlist=[''])
    
    for name, obj in inspect.getmembers(models_module, inspect.isclass):
        # Check if it's a SQLModel subclass with table=True
        if (issubclass(obj, SQLModel) and 
            obj != SQLModel and 
            obj != BaseModel and
            hasattr(obj, '__table__') and 
            obj.__table__ is not None):
            
            # Use the actual table name from SQLModel metadata
            table_name = obj.__table__.name.lower()
            mapping[table_name] = obj
            
            # Also add pluralized version for convenience (e.g., "user" -> "users")
            # Simple pluralization for common cases
            if not table_name.endswith('s'):
                plural_name = table_name + 's'
                if plural_name not in mapping:  # Don't override if already exists
                    mapping[plural_name] = obj
    
    return mapping

def get_model_mapping() -> Dict[str, Type[SQLModel]]:
    """Get model mapping, building it dynamically if not cached."""
    global _MODEL_MAPPING_CACHE
    if _MODEL_MAPPING_CACHE is None:
        _MODEL_MAPPING_CACHE = _build_model_mapping()
    return _MODEL_MAPPING_CACHE

def get_model_class(table_name: str) -> Type[SQLModel]:
    """Get model class for a table name, raising error if not found."""
    mapping = get_model_mapping()
    if table_name not in mapping:
        raise HTTPException(
            status_code=404, 
            detail=f"Table '{table_name}' not found. Available tables: {list(mapping.keys())}"
        )
    model_class = mapping[table_name]
    normalized_name = table_name.lower()
    if normalized_name not in SYSTEM_TABLES and not hasattr(model_class, "company_id"):
        raise HTTPException(
            status_code=403,
            detail="This resource requires a dedicated, explicitly authorized workflow.",
        )
    return model_class


def _sync_service_subscription_membership(session: Session, service: Service, company_id: str) -> None:
    """Keep the client subscription offering synchronized with subscription services."""
    existing = session.exec(
        sql_select(Membership)
        .where(Membership.service_id == service.id)
        .where(Membership.company_id == company_id)
    ).first()
    if str(getattr(service, "sale_type", "one_time") or "one_time") != "subscription":
        if existing:
            existing.is_active = False
            session.add(existing)
        return

    interval_count = int(getattr(service, "subscription_interval_count", None) or 1)
    interval_unit = str(getattr(service, "subscription_interval_unit", None) or "month")
    billing_frequency = {
        ("day", 1): "daily",
        ("week", 1): "weekly",
        ("month", 1): "monthly",
        ("year", 1): "yearly",
    }.get((interval_unit, interval_count), "custom")
    if existing is None:
        existing = Membership(
            name=service.name,
            description=service.description,
            price=service.price,
            billing_frequency=billing_frequency,
            service_id=service.id,
            company_id=company_id,
            is_active=True,
        )
    else:
        existing.name = service.name
        existing.description = service.description
        existing.price = service.price
        existing.billing_frequency = billing_frequency
        existing.is_active = True
    session.add(existing)


def _sync_client_memberships(
    session: Session,
    client_id: UUID,
    membership_ids: Optional[list[UUID]],
    company_id: Optional[str],
) -> None:
    if membership_ids is None:
        return

    requested_ids = set(membership_ids)
    existing_stmt = sql_select(ClientMembership).where(ClientMembership.client_id == client_id)
    if company_id:
        existing_stmt = existing_stmt.where(ClientMembership.company_id == company_id)
    existing_links = session.exec(existing_stmt).all()
    existing_ids = {link.membership_id for link in existing_links}

    to_remove = [link for link in existing_links if link.membership_id not in requested_ids]
    for link in to_remove:
        session.delete(link)

    to_add_ids = [mid for mid in requested_ids if mid not in existing_ids]
    if to_add_ids:
        valid_membership_stmt = sql_select(Membership).where(Membership.id.in_(to_add_ids))
        if company_id:
            valid_membership_stmt = valid_membership_stmt.where(Membership.company_id == company_id)
        valid_memberships = session.exec(valid_membership_stmt).all()
        valid_ids = {m.id for m in valid_memberships}

        for membership_id in to_add_ids:
            if membership_id in valid_ids:
                session.add(
                    ClientMembership(
                        client_id=client_id,
                        membership_id=membership_id,
                        company_id=company_id,
                    )
                )


def _save_inventory_supplier_product(
    session: Session,
    inventory: Inventory,
    data: dict,
    company_id: str,
) -> None:
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="Supplier product details must be an object")

    try:
        supplier_id = UUID(str(data.get("supplier_id")))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="A valid supplier is required")

    try:
        inventory_supplier_id = UUID(str(inventory.supplier_id))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Inventory item must have a valid preferred supplier")
    if supplier_id != inventory_supplier_id:
        raise HTTPException(status_code=400, detail="Supplier product must match the item's preferred supplier")

    supplier = session.get(Supplier, supplier_id)
    if not supplier or supplier.company_id != company_id:
        raise HTTPException(status_code=404, detail="Supplier not found")

    product = session.exec(
        sql_select(SupplierProduct).where(
            SupplierProduct.supplier_id == supplier_id,
            SupplierProduct.inventory_id == inventory.id,
            SupplierProduct.company_id == company_id,
        )
    ).first()
    if product is None:
        product = SupplierProduct(
            supplier_id=supplier_id,
            inventory_id=inventory.id,
            company_id=company_id,
        )

    product.is_preferred = True
    inventory.supplier_id = supplier_id

    other_products = session.exec(
        sql_select(SupplierProduct).where(
            SupplierProduct.inventory_id == inventory.id,
            SupplierProduct.company_id == company_id,
            SupplierProduct.id != product.id,
        )
    ).all()
    for other in other_products:
        other.is_preferred = False
        session.add(other)
    session.add(product)


# ─── [6] ROUTER DEFINITION ────────────────────────────────────────────────────
router = APIRouter()

# ─── [7] FILTER COERCION HELPER ───────────────────────────────────────────────
def _coerce_filter_value(model_class: Type[SQLModel], column: str, raw_value: str) -> Any:
    field_info = model_class.model_fields.get(column)
    if field_info is None:
        return raw_value

    annotation = field_info.annotation

    if annotation is UUID:
        return UUID(raw_value)
    if annotation is int:
        return int(raw_value)
    if annotation is float:
        return float(raw_value)
    if annotation is bool:
        lowered = raw_value.lower()
        if lowered in {"true", "1", "yes", "y", "t"}:
            return True
        if lowered in {"false", "0", "no", "n", "f"}:
            return False
        return bool(raw_value)

    return raw_value


def _can_view_all_schedules(current_user: User, session: Session) -> bool:
    if current_user.role == UserRole.ADMIN:
        return True

    permissions = set(get_user_permissions_list(current_user, session))
    return any(
        permission in permissions
        for permission in ("schedule:view_all", "schedule:write_all", "schedule:admin")
    )


def _apply_schedule_visibility_scope(stmt, current_user: User, session: Session):
    if _can_view_all_schedules(current_user, session):
        return stmt

    attended_schedule_ids = sql_select(ScheduleAttendee.schedule_id).where(
        ScheduleAttendee.user_id == current_user.id
    )
    if current_user.company_id:
        attended_schedule_ids = attended_schedule_ids.where(
            ScheduleAttendee.company_id == current_user.company_id
        )

    return stmt.where(
        or_(
            Schedule.employee_id == current_user.id,
            Schedule.id.in_(attended_schedule_ids),
        )
    )

# ─── UNDO RECORDING & EXECUTION ────────────────────────────────────────────────
UNDO_EXCLUDED_TABLES = {"user_undo_action", "document_blob", "schema_migration", "audit_log"}


def _extract_entity_title(record: Any, table_name: str) -> str:
    """Derive human-friendly entity name from a record."""
    for field in ("name", "title", "po_number", "original_filename", "filename", "username", "first_name", "description"):
        val = getattr(record, field, None)
        if val:
            if field == "first_name" and getattr(record, "last_name", None):
                return f"{val} {getattr(record, 'last_name')}"
            return str(val)
    return table_name.rstrip("s").replace("_", " ").capitalize()


def _serialize_row_to_json(record: Any) -> str:
    """Serialize all column attributes of a SQLModel instance to a JSON string."""
    data = {}
    for col in record.__table__.columns:
        val = getattr(record, col.name, None)
        if isinstance(val, UUID):
            data[col.name] = str(val)
        elif isinstance(val, datetime):
            data[col.name] = val.isoformat()
        elif hasattr(val, "value"):
            data[col.name] = val.value
        elif isinstance(val, (bytes, bytearray)):
            data[col.name] = None
        else:
            data[col.name] = val
    return json.dumps(data)


def _record_undo_action(
    session: Session,
    user_id: UUID,
    action_type: str,
    table_name: str,
    record_id: str,
    entity_title: Optional[str] = None,
    before_state: Optional[str] = None,
) -> None:
    """Record an undo action and prune so at most 10 actions are kept for the user."""
    if table_name.lower() in UNDO_EXCLUDED_TABLES:
        return

    try:
        undo = UserUndoAction(
            user_id=user_id,
            action_type=action_type,
            table_name=table_name,
            record_id=str(record_id),
            entity_title=entity_title,
            before_state=before_state,
            created_at=datetime.utcnow(),
        )
        session.add(undo)
        session.flush()

        recent_actions = session.exec(
            sql_select(UserUndoAction)
            .where(UserUndoAction.user_id == user_id)
            .order_by(UserUndoAction.created_at.desc())
        ).all()

        if len(recent_actions) > 10:
            for extra_act in recent_actions[10:]:
                session.delete(extra_act)
    except Exception as exc:
        logger.warning("Failed to record undo action for %s: %s", table_name, exc)


@router.post("/undo")
def undo_last_action(
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """
    Undo the user's most recent database action (insert, update, delete).
    Maintains a maximum of 10 actions per user.
    """
    last_action = session.exec(
        sql_select(UserUndoAction)
        .where(UserUndoAction.user_id == current_user.id)
        .order_by(UserUndoAction.created_at.desc())
    ).first()

    if not last_action:
        return {"success": False, "message": "Can no longer undo"}

    action_type = last_action.action_type
    table_name = last_action.table_name
    record_id = last_action.record_id
    entity_title = last_action.entity_title or table_name
    before_state = json.loads(last_action.before_state) if last_action.before_state else None

    if action_type == "DELETE_FEATURE_BUNDLE" and table_name == "descriptive_feature_bundle":
        try:
            if not isinstance(before_state, dict):
                raise ValueError("Feature snapshot is missing or invalid.")
            if not before_state.get("feature"):
                raise ValueError("Feature snapshot does not contain the feature.")
            if before_state["feature"][0].get("company_id") != current_user.company_id:
                raise ValueError("Feature snapshot belongs to another company.")
            if session.get(DescriptiveFeature, UUID(record_id)):
                raise ValueError("A feature with this ID already exists.")

            model_by_snapshot_key = {
                "feature": DescriptiveFeature,
                "options": FeatureOption,
                "inventory_features": InventoryFeature,
                "option_data": InventoryFeatureOptionData,
                "combinations": InventoryFeatureCombination,
            }
            for key in ("feature", "options", "inventory_features", "option_data", "combinations"):
                rows = before_state.get(key, [])
                if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
                    raise ValueError(f"Feature snapshot section '{key}' is invalid.")
                for row in rows:
                    session.add(model_by_snapshot_key[key](**row))

            session.delete(last_action)
            session.commit()
            return {"success": True, "message": f"Undid deletion of feature {entity_title}"}
        except Exception as exc:
            session.rollback()
            return {"success": False, "message": f"Failed to restore feature {entity_title}: {str(exc)}"}

    try:
        model_class = get_model_class(table_name)
    except Exception:
        session.delete(last_action)
        session.commit()
        return {"success": False, "message": f"Could not undo action for table {table_name}"}

    try:
        if action_type == "INSERT":
            rec = session.get(model_class, UUID(record_id))
            if rec:
                session.delete(rec)
                action_text = f"Undid creation of {entity_title}"
            else:
                action_text = f"Undid creation of {entity_title} (record already removed)"

        elif action_type == "DELETE":
            if before_state:
                restored_data = {}
                for col in model_class.__table__.columns:
                    if col.name in before_state:
                        val = before_state[col.name]
                        if val is not None and "UUID" in str(col.type).upper():
                            try:
                                val = UUID(str(val))
                            except Exception:
                                pass
                        elif val is not None and ("DATE" in str(col.type).upper() or "TIME" in str(col.type).upper()):
                            try:
                                val = datetime.fromisoformat(str(val))
                            except Exception:
                                pass
                        restored_data[col.name] = val
                restored_record = model_class(**restored_data)
                session.add(restored_record)
                action_text = f"Undid deletion of {entity_title}"
            else:
                action_text = f"Could not restore {entity_title} (no snapshot)"

        elif action_type == "UPDATE":
            rec = session.get(model_class, UUID(record_id))
            if rec and before_state:
                for col in model_class.__table__.columns:
                    if col.name in before_state and col.name not in ("id", "created_at"):
                        val = before_state[col.name]
                        if val is not None and "UUID" in str(col.type).upper():
                            try:
                                val = UUID(str(val))
                            except Exception:
                                pass
                        elif val is not None and ("DATE" in str(col.type).upper() or "TIME" in str(col.type).upper()):
                            try:
                                val = datetime.fromisoformat(str(val))
                            except Exception:
                                pass
                        setattr(rec, col.name, val)
                if hasattr(rec, "updated_at"):
                    rec.updated_at = datetime.utcnow()
                session.add(rec)
                action_text = f"Undid update of {entity_title}"
            else:
                action_text = f"Could not restore {entity_title} (record not found or no snapshot)"

        session.delete(last_action)
        session.commit()
        return {"success": True, "message": action_text}

    except Exception as exc:
        session.rollback()
        return {"success": False, "message": f"Failed to undo: {str(exc)}"}

# ─── [8] INSERT ENDPOINTS ──────────────────────────────────────────────────────
@router.post("/{table_name}/insert")
async def insert_with_file(
    table_name: str,
    request: Request,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """
    Flexible insert endpoint that handles both JSON and multipart/form-data.
    When a file is included (for document uploads), it processes the file and
    extracts form fields. Otherwise, it parses JSON body.
    """
    model_class = get_model_class(table_name)
    _guard_managed_inventory_table(model_class)
    _require_isud_permission(current_user, session, table_name, "write")
    record_data: Dict[str, Any] = {}

    content_type = request.headers.get("content-type", "")

    if "multipart/form-data" in content_type:
        # Handle multipart form data (file uploads)
        form = await request.form()
        uploaded_file: Optional[StarletteUploadFile] = None

        # Extract all form fields
        for key, value in form.items():
            if isinstance(value, StarletteUploadFile):
                # Store the file for processing
                if key == "file":
                    uploaded_file = value
            else:
                # Convert empty strings to None for optional fields
                if value == "" or value == "null" or value == "undefined":
                    record_data[key] = None
                else:
                    record_data[key] = value

        # Handle file upload for document table
        if uploaded_file and table_name.lower() in ("document", "documents"):
            # Read file contents
            contents = await uploaded_file.read()
            stored_file = store_document_upload(uploaded_file.filename, contents, UPLOAD_DIR)

            # Add file metadata to record
            record_data["filename"] = stored_file.filename
            record_data["original_filename"] = uploaded_file.filename or "unknown"
            record_data["file_path"] = stored_file.file_path
            record_data["file_size"] = len(contents)
            record_data["content_type"] = uploaded_file.content_type or "application/octet-stream"

            # Store raw bytes for later (saved to DocumentBlob after commit)
            _file_bytes = contents
        else:
            _file_bytes = None
    else:
        # Handle JSON body
        try:
            record_data = await request.json()
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid request body")
        _file_bytes = None

    _sanitize_contact_verification_fields(model_class, record_data)
    is_inventory_table = table_name.lower() in ('inventory', 'item', 'items')
    asset_units_payload = record_data.pop('asset_units', None) if is_inventory_table else None
    supplier_product_payload = record_data.pop('supplier_product', None) if is_inventory_table else None
    if is_inventory_table:
        _validate_inventory_purchase_details(record_data)

    # Special handling for user table: hash plain password into password_hash
    if table_name.lower() in ('user', 'users') and 'password' in record_data:
        plain_password = record_data.pop('password')
        if plain_password:
            record_data['password_hash'] = User.hash_password(plain_password)

    # Auto-inject company_id for tenant-scoped tables
    if table_name.lower() not in SYSTEM_TABLES and hasattr(model_class, 'company_id'):
        if not current_user.company_id:
            raise HTTPException(status_code=400, detail="Cannot create tenant-scoped record without an assigned company.")
        record_data['company_id'] = current_user.company_id

    if model_class is Service and "task_automation_json" in record_data:
        record_data["task_automation_json"] = normalize_service_task_automation(
            record_data["task_automation_json"],
            session,
            current_user.company_id or "",
        )

    try:
        record = model_class(**record_data)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid data: {str(e)}")
    if isinstance(record, Inventory) and str(record.type or "").lower() != "resource":
        if not float(record.quantity or 0).is_integer():
            raise HTTPException(status_code=400, detail="Only resource stock quantities may be fractional.")
        if record.min_stock_level is not None and not float(record.min_stock_level).is_integer():
            raise HTTPException(status_code=400, detail="Only resource stock thresholds may be fractional.")

    session.add(record)
    try:
        session.flush()
        if isinstance(record, Schedule):
            _apply_schedule_execution(session, record, current_user.company_id or "")
            sync_service_automation_tasks(
                session,
                record,
                current_user.company_id or "",
            )
        if isinstance(record, Service):
            _sync_service_subscription_membership(session, record, current_user.company_id or "")
        if isinstance(record, Inventory):
            create_opening_stock_layer(session, record)
        if is_inventory_table and str(getattr(record, 'type', '') or '').upper() == 'ASSET':
            _create_initial_asset_units_for_inventory(session, record, current_user.company_id or "", asset_units_payload)
        if is_inventory_table and supplier_product_payload is not None:
            if not isinstance(record, Inventory):
                raise HTTPException(status_code=400, detail="Supplier products can only be linked to inventory items")
            _save_inventory_supplier_product(
                session,
                record,
                supplier_product_payload,
                current_user.company_id or "",
            )
        if isinstance(record, Inventory):
            from inventory_replenishment import maybe_generate_immediate_draft
            maybe_generate_immediate_draft(session, record)
        session.commit()
    except HTTPException:
        session.rollback()
        raise
    except Exception as e:
        session.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")
    session.refresh(record)

    _record_undo_action(
        session=session,
        user_id=current_user.id,
        action_type="INSERT",
        table_name=table_name,
        record_id=str(record.id),
        entity_title=_extract_entity_title(record, table_name),
    )
    session.commit()

    # Serialize response BEFORE blob save (blob save may corrupt session state)
    result = _serialize_record(record, table_name, session)

    # Save file data to DocumentBlob table (separate from document metadata)
    if _file_bytes is not None:
        try:
            add_document_blob(session, record.id, _file_bytes)
            session.commit()
        except Exception:
            session.rollback()

    return result


@router.post("/sale_transaction/webhooks/stripe", include_in_schema=False)
async def sale_transaction_stripe_webhook(
    request: Request,
    stripe_signature: str = Header(None, alias="stripe-signature"),
    session: Session = Depends(get_session),
):
    payload = await request.body()

    try:
        event = _construct_stripe_event(payload, stripe_signature, session)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=400, detail="Webhook parse error.")

    payload_obj = event["data"]["object"]
    metadata = payload_obj.get("metadata", {}) if isinstance(payload_obj, dict) else {}
    sale_id = metadata.get("sale_transaction_id") or payload_obj.get("client_reference_id")
    if not sale_id:
        return {"received": True}

    try:
        sale_uuid = UUID(str(sale_id))
    except (TypeError, ValueError):
        return {"received": True}

    sale = session.get(SaleTransaction, sale_uuid)
    if not sale:
        return {"received": True}

    if event["type"] in {"checkout.session.completed", "payment_intent.succeeded"}:
        sale.paid_at = sale.paid_at or datetime.utcnow()
        if event["type"] == "checkout.session.completed":
            sale.stripe_checkout_session_id = payload_obj.get("id") or sale.stripe_checkout_session_id
            sale.stripe_payment_intent_id = payload_obj.get("payment_intent") or sale.stripe_payment_intent_id
        else:
            sale.stripe_payment_intent_id = payload_obj.get("id") or sale.stripe_payment_intent_id
            sale.stripe_charge_id = payload_obj.get("latest_charge") or sale.stripe_charge_id
        if getattr(sale, "schedule_id", None):
            schedule = session.get(Schedule, sale.schedule_id)
            if schedule is not None:
                schedule.is_paid = True
                schedule.sale_transaction_id = sale.id
        if not getattr(sale, "receipt_emailed_at", None):
            if _send_sale_receipt_email(session, sale):
                sale.receipt_emailed_at = datetime.utcnow()
        try:
            _consume_sale_transaction_inventory(session, sale_uuid)
            session.add(sale)
            session.commit()
        except Exception:
            session.rollback()
            raise HTTPException(status_code=500, detail="Failed to persist sale payment status.")

    return {"received": True}


@router.post("/sale_transaction/{sale_id}/consume-inventory")
def finalize_sale_inventory(
    sale_id: UUID,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Consume all sale stock only after its complete set of line items is persisted."""
    _require_isud_permission(current_user, session, "sale_transaction", "write")
    sale = session.exec(
        sql_select(SaleTransaction).where(
            SaleTransaction.id == sale_id,
            SaleTransaction.company_id == (current_user.company_id or ""),
        )
    ).first()
    if not sale:
        raise HTTPException(status_code=404, detail="Sale transaction not found.")
    if not (sale.paid_at or str(sale.payment_method or "").lower() == "cash"):
        raise HTTPException(status_code=409, detail="Inventory can only be consumed for a paid sale.")

    try:
        low_stock_warnings = _consume_sale_transaction_inventory(session, sale_id)
        session.commit()
    except Exception as exc:
        session.rollback()
        logger.exception("Failed to consume stock for sale transaction %s", sale_id)
        raise HTTPException(status_code=500, detail=f"Failed to consume inventory for sale: {exc}")

    session.refresh(sale)
    return {
        "sale_transaction_id": str(sale.id),
        "inventory_consumed_at": sale.inventory_consumed_at,
        "low_stock_warnings": low_stock_warnings,
    }


@router.post("/schedules/backfill-03200-paid")
async def backfill_03200_paid_appointments(
    current_user: User = Depends(get_current_user),
):
    """Backfill unpaid historical appointments before today for company 03200 as paid."""
    user_company = getattr(current_user, "company_id", None)
    if user_company != "03200" and current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Unauthorized for company 03200 backfill")

    try:
        from migrations.backfill_03200_appointments import run_migration
    except ModuleNotFoundError:
        from migrations.backfill_03200_appointments import run_migration  # type: ignore

    from database import engine
    try:
        return run_migration(engine)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Backfill execution failed: {exc}")


@router.post("/schedules/{schedule_id}/initiate-refund")
async def initiate_schedule_refund(
    schedule_id: UUID,
    payload: Dict[str, Any],
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Initiate an appointment refund and unlock paid state with elevated permission."""
    permissions = set(get_user_permissions_list(current_user, session))
    has_refund_access = (
        current_user.role == UserRole.ADMIN
        or "schedule:initiate_refunds" in permissions
        or "schedule:admin" in permissions
    )
    if not has_refund_access:
        raise HTTPException(status_code=403, detail="Missing permission: schedule:initiate_refunds")

    schedule_stmt = sql_select(Schedule).where(Schedule.id == schedule_id)
    if hasattr(Schedule, "company_id"):
        schedule_stmt = schedule_stmt.where(Schedule.company_id == current_user.company_id)
    schedule = session.exec(schedule_stmt).first()
    if not schedule:
        raise HTTPException(status_code=404, detail="Schedule not found")

    if not getattr(schedule, "is_paid", False):
        raise HTTPException(status_code=400, detail="Schedule is not marked as paid.")

    reason = str((payload or {}).get("reason") or "").strip()
    sale = session.get(SaleTransaction, schedule.sale_transaction_id) if getattr(schedule, "sale_transaction_id", None) else None
    refund_mode = "manual"

    # Attempt Stripe refund for non-cash transactions when enough Stripe context exists.
    if sale and str(getattr(sale, "payment_method", "") or "").strip().lower() != "cash":
        stripe_cfg = _get_company_stripe_settings(session, getattr(sale, "company_id", None) or current_user.company_id)
        if not stripe_cfg["enabled"] or not stripe_cfg["secret_key"]:
            raise HTTPException(status_code=400, detail="Stripe is not configured for refunds.")
        if not getattr(sale, "stripe_payment_intent_id", None) and not getattr(sale, "stripe_charge_id", None):
            raise HTTPException(status_code=400, detail="Sale has no Stripe identifiers to refund.")

        try:
            stripe.api_key = stripe_cfg["secret_key"]
            refund_payload = {
                "metadata": {
                    "schedule_id": str(schedule.id),
                    "sale_transaction_id": str(sale.id),
                    "company_id": str(current_user.company_id or ""),
                }
            }
            if reason:
                refund_payload["metadata"]["reason"] = reason

            if getattr(sale, "stripe_payment_intent_id", None):
                refund_payload["payment_intent"] = sale.stripe_payment_intent_id
            else:
                refund_payload["charge"] = sale.stripe_charge_id

            stripe.Refund.create(**refund_payload)
            refund_mode = "stripe"
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Stripe refund failed: {str(exc)}")

    schedule.is_paid = False
    schedule.sale_transaction_id = None
    timestamp = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    audit_note = f"[Refund initiated {timestamp} by {current_user.username or 'user'} via {refund_mode}]"
    if reason:
        audit_note = f"{audit_note} {reason}"
    schedule.notes = f"{(schedule.notes or '').strip()}\n{audit_note}".strip()

    session.add(schedule)
    try:
        session.commit()
    except Exception as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to persist refund initiation: {str(exc)}")
    session.refresh(schedule)

    return {
        "ok": True,
        "schedule_id": str(schedule.id),
        "is_paid": schedule.is_paid,
        "refund_mode": refund_mode,
    }

@router.post("/{table_name}")
async def insert(
    table_name: str,
    record_data: Dict[str, Any],
    request: Request,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Standard JSON insert endpoint."""
    model_class = get_model_class(table_name)
    _guard_managed_inventory_table(model_class)
    _require_isud_permission(current_user, session, table_name, "write")
    _sanitize_contact_verification_fields(model_class, record_data)

    membership_ids = None
    if table_name.lower() in ('client', 'clients'):
        membership_ids = record_data.pop('membership_ids', None)

    is_inventory_table = table_name.lower() in ('inventory', 'item', 'items')
    supplier_product_payload = record_data.pop('supplier_product', None) if is_inventory_table else None

    asset_units_payload = record_data.pop('asset_units', None) if is_inventory_table else None
    if is_inventory_table:
        _validate_inventory_purchase_details(record_data)

    # Special handling for user table: hash plain password into password_hash
    if table_name.lower() in ('user', 'users') and 'password' in record_data:
        plain_password = record_data.pop('password')
        if plain_password:
            record_data['password_hash'] = User.hash_password(plain_password)

    # Auto-inject company_id for tenant-scoped tables
    if table_name.lower() not in SYSTEM_TABLES and hasattr(model_class, 'company_id'):
        if not current_user.company_id:
            raise HTTPException(status_code=400, detail="Cannot create tenant-scoped record without an assigned company.")
        record_data['company_id'] = current_user.company_id

    if model_class is Service and "task_automation_json" in record_data:
        record_data["task_automation_json"] = normalize_service_task_automation(
            record_data["task_automation_json"],
            session,
            current_user.company_id or "",
        )

    normalized_table = table_name.lower()
    if normalized_table in ("sale_transaction", "sale_transactions") and record_data.get("schedule_id"):
        try:
            schedule_id = UUID(str(record_data["schedule_id"]))
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="Invalid schedule_id")

        # Serialize payment attempts for one appointment across all API workers.
        session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:schedule_id))"), {"schedule_id": str(schedule_id)})
        schedule = session.exec(
            sql_select(Schedule).where(
                Schedule.id == schedule_id,
                Schedule.company_id == (current_user.company_id or ""),
            )
        ).first()
        if not schedule:
            session.rollback()
            raise HTTPException(status_code=404, detail="Schedule not found")

        existing_sale = session.exec(
            sql_select(SaleTransaction).where(
                SaleTransaction.schedule_id == schedule_id,
                SaleTransaction.company_id == (current_user.company_id or ""),
            ).order_by(SaleTransaction.created_at)
        ).first()
        if existing_sale:
            existing_is_paid = bool(
                getattr(schedule, "is_paid", False)
                or existing_sale.paid_at
                or str(existing_sale.payment_method or "").lower() == "cash"
            )
            if not existing_is_paid:
                session.rollback()
                raise HTTPException(status_code=409, detail="Payment is already in progress for this appointment")

            for field in ("client_id", "employee_id", "subtotal", "discount_amount", "tax_amount", "total", "payment_method"):
                if field in record_data:
                    setattr(existing_sale, field, record_data[field])
            existing_sale.updated_at = datetime.utcnow()
            schedule.is_paid = True
            schedule.sale_transaction_id = existing_sale.id
            schedule.updated_at = datetime.utcnow()
            session.add(existing_sale)
            session.add(schedule)
            session.commit()
            session.refresh(existing_sale)
            result = _serialize_record(existing_sale, table_name, session)
            result["reused_existing"] = True
            result["duplicate_payment_rejected"] = True
            return result

    if normalized_table in ("sale_transaction_item", "sale_transaction_items") and record_data.get("sale_transaction_id"):
        sale = session.get(SaleTransaction, UUID(str(record_data["sale_transaction_id"])))
        if sale and sale.schedule_id:
            existing_item = session.exec(
                sql_select(SaleTransactionItem).where(
                    SaleTransactionItem.sale_transaction_id == sale.id,
                    SaleTransactionItem.item_type == record_data.get("item_type"),
                    SaleTransactionItem.item_id == record_data.get("item_id"),
                )
            ).first()
            if existing_item:
                for field in ("item_name", "unit_price", "quantity", "line_total", "mix_selections", "options_json"):
                    if field in record_data:
                        setattr(existing_item, field, record_data[field])
                existing_item.updated_at = datetime.utcnow()
                session.add(existing_item)
                session.commit()
                session.refresh(existing_item)
                result = _serialize_record(existing_item, table_name, session)
                result["reused_existing"] = True
                return result

    if is_inventory_table:
        _normalize_inventory_cost_fields(record_data, apply_default_purchase_date=True)

    try:
        record = model_class(**record_data)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid data: {str(e)}")

    session.add(record)
    try:
        session.flush()
        if isinstance(record, Schedule):
            _apply_schedule_execution(session, record, current_user.company_id or "")
            sync_service_automation_tasks(
                session,
                record,
                current_user.company_id or "",
            )
        if isinstance(record, Inventory):
            create_opening_stock_layer(session, record)
        if is_inventory_table and str(getattr(record, 'type', '') or '').upper() == 'ASSET':
            _create_initial_asset_units_for_inventory(session, record, current_user.company_id or "", asset_units_payload)
        if is_inventory_table and supplier_product_payload is not None:
            if not isinstance(record, Inventory):
                raise HTTPException(status_code=400, detail="Supplier products can only be linked to inventory items")
            _save_inventory_supplier_product(
                session,
                record,
                supplier_product_payload,
                current_user.company_id or "",
            )
        session.commit()
    except HTTPException:
        session.rollback()
        raise
    except Exception as e:
        session.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")
    session.refresh(record)

    checkout_url = ""
    checkout_session_id = None
    if table_name.lower() in ("sale_transaction", "sale_transactions"):
        try:
            checkout_url, checkout_session_id = _create_sale_checkout_session(record, request, session)
            if checkout_session_id:
                record.stripe_checkout_session_id = checkout_session_id
                session.add(record)
                session.commit()
                session.refresh(record)
        except HTTPException:
            raise
        except Exception as exc:
            session.rollback()
            raise HTTPException(status_code=502, detail=f"Stripe checkout creation failed: {str(exc)}")

    if table_name.lower() in ('client', 'clients') and membership_ids is not None:
        try:
            _sync_client_memberships(session, record.id, membership_ids, current_user.company_id)
            session.commit()
        except Exception as e:
            session.rollback()
            raise HTTPException(status_code=500, detail=f"Failed to save client memberships: {str(e)}")
        session.refresh(record)

    _record_undo_action(
        session=session,
        user_id=current_user.id,
        action_type="INSERT",
        table_name=table_name,
        record_id=str(record.id),
        entity_title=_extract_entity_title(record, table_name),
    )
    session.commit()

    result = _serialize_record(record, table_name, session)
    if checkout_url:
        result["checkout_url"] = checkout_url
    if checkout_session_id:
        result["stripe_checkout_session_id"] = checkout_session_id
    return result

# ─── [9] UPDATE ENDPOINTS ──────────────────────────────────────────────────────
@router.put("/{table_name}/{record_id}")
async def update_by_id(
    table_name: str,
    record_id: UUID,
    record_data: Dict[str, Any],
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    model_class = get_model_class(table_name)
    _guard_managed_inventory_table(model_class)
    _require_isud_permission(current_user, session, table_name, "write")
    _sanitize_contact_verification_fields(model_class, record_data)
    if model_class is Inventory and "quantity" in record_data:
        raise HTTPException(
            status_code=409,
            detail="Inventory quantity must be changed through the audited stock-adjustment workflow.",
        )

    # Prevent changing company_id
    record_data.pop('company_id', None)

    if model_class is Service and "task_automation_json" in record_data:
        record_data["task_automation_json"] = normalize_service_task_automation(
            record_data["task_automation_json"],
            session,
            current_user.company_id or "",
        )

    stmt = sql_select(model_class).where(getattr(model_class, "id") == record_id)
    if model_class is Schedule:
        stmt = stmt.with_for_update()
    if table_name.lower() not in SYSTEM_TABLES and hasattr(model_class, 'company_id'):
        if not current_user.company_id:
            raise HTTPException(status_code=404, detail=f"Record not found in {table_name}")
        stmt = stmt.where(getattr(model_class, 'company_id') == current_user.company_id)
    if table_name.lower() in ("schedule", "schedules"):
        stmt = _apply_schedule_visibility_scope(stmt, current_user, session)
    record = session.exec(stmt).first()
    if not record:
        raise HTTPException(status_code=404, detail=f"Record not found in {table_name}")
    _reset_contact_verification_if_email_changed(record, record_data)
    if isinstance(record, Inventory) and "min_stock_level" in record_data:
        value = record_data["min_stock_level"]
        if value is not None and str(record.type or "").lower() != "resource":
            try:
                if not float(value).is_integer():
                    raise HTTPException(status_code=400, detail="Only resource stock thresholds may be fractional.")
            except (TypeError, ValueError):
                raise HTTPException(status_code=400, detail="min_stock_level must be a non-negative number.")

    before_json = _serialize_row_to_json(record)
    entity_title = _extract_entity_title(record, table_name)

    if table_name.lower() in ("schedule", "schedules") and "is_paid" in record_data:
        permissions = set(get_user_permissions_list(current_user, session))
        current_paid = bool(getattr(record, "is_paid", False))
        requested_paid = bool(record_data.get("is_paid"))

        if not current_paid and requested_paid:
            has_approve_permission = (
                current_user.role == UserRole.ADMIN
                or "schedule:approve_payments" in permissions
                or "schedule:admin" in permissions
            )
            if not has_approve_permission:
                raise HTTPException(status_code=403, detail="Missing permission: schedule:approve_payments")

        if current_paid and not requested_paid:
            has_refund_permission = (
                current_user.role == UserRole.ADMIN
                or "schedule:initiate_refunds" in permissions
                or "schedule:admin" in permissions
            )
            if not has_refund_permission:
                raise HTTPException(status_code=403, detail="Missing permission: schedule:initiate_refunds")

    membership_ids = None
    if table_name.lower() in ('client', 'clients'):
        membership_ids = record_data.pop('membership_ids', None)

    is_inventory_table = table_name.lower() in ('inventory', 'item', 'items')
    supplier_product_payload = record_data.pop('supplier_product', None) if is_inventory_table else None
    if is_inventory_table:
        _validate_inventory_purchase_details(record_data)

    if table_name.lower() in ('inventory', 'item', 'items') and 'cost_type' in record_data:
        _normalize_inventory_cost_fields(record_data)

    # Special handling for user table: hash plain password into password_hash
    if table_name.lower() in ('user', 'users') and 'password' in record_data:
        plain_password = record_data.pop('password')
        if plain_password:
            record_data['password_hash'] = User.hash_password(plain_password)

    was_cancelled = isinstance(record, Schedule) and str(record.status or "").lower() == "cancelled"
    for key, value in record_data.items():
        if hasattr(record, key) and key not in ["id", "created_at", "updated_at", "company_id"]:
            setattr(record, key, value)

    if is_inventory_table and supplier_product_payload is not None:
        if not isinstance(record, Inventory):
            raise HTTPException(status_code=400, detail="Supplier products can only be linked to inventory items")
        _save_inventory_supplier_product(
            session,
            record,
            supplier_product_payload,
            current_user.company_id or "",
        )

    if hasattr(record, "updated_at"):
        from datetime import datetime
        record.updated_at = datetime.utcnow()

    low_stock_warnings = []
    if isinstance(record, Schedule):
        low_stock_warnings = _apply_schedule_execution(
            session,
            record,
            current_user.company_id or "",
        )
        sync_service_automation_tasks(
            session,
            record,
            current_user.company_id or "",
            was_cancelled=was_cancelled,
        )
    if isinstance(record, Service):
        _sync_service_subscription_membership(session, record, current_user.company_id or "")

    session.add(record)
    try:
        session.commit()
    except Exception as e:
        session.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")
    session.refresh(record)

    if table_name.lower() in ('client', 'clients') and membership_ids is not None:
        try:
            _sync_client_memberships(session, record.id, membership_ids, current_user.company_id)
            session.commit()
        except Exception as e:
            session.rollback()
            raise HTTPException(status_code=500, detail=f"Failed to save client memberships: {str(e)}")
        session.refresh(record)

    _record_undo_action(
        session=session,
        user_id=current_user.id,
        action_type="UPDATE",
        table_name=table_name,
        record_id=str(record_id),
        entity_title=entity_title,
        before_state=before_json,
    )
    session.commit()

    result = _serialize_record(record, table_name, session)
    if low_stock_warnings:
        result["low_stock_warnings"] = low_stock_warnings
    return result


# ─── [10] SPECIAL ENDPOINTS ───────────────────────────────────────────────────
# ===== INVENTORY LOCATIONS ENDPOINT (must be before generic routes) =====

@router.get("/inventory/locations")
async def get_inventory_locations(
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Get all unique locations from inventory items"""
    try:
        # Query distinct locations from inventory table — always scoped to company
        result = session.execute(
            sql_select(Inventory.location).where(
                and_(Inventory.location.isnot(None), Inventory.company_id == current_user.company_id)
            ).distinct()
        )
        locations = [row[0] for row in result.fetchall() if row[0]]
        return {"locations": sorted(locations)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to fetch locations: {str(e)}")


@router.get("/inventory/{inventory_id}/adjustments")
def get_inventory_adjustments(
    inventory_id: UUID,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    _require_isud_permission(current_user, session, "inventory", "read")
    inventory = session.exec(
        sql_select(Inventory).where(
            Inventory.id == inventory_id,
            Inventory.company_id == (current_user.company_id or ""),
        )
    ).first()
    if not inventory:
        raise HTTPException(status_code=404, detail="Inventory item not found.")
    return session.exec(
        sql_select(InventoryStockAdjustment)
        .where(
            InventoryStockAdjustment.inventory_id == inventory_id,
            InventoryStockAdjustment.company_id == (current_user.company_id or ""),
        )
        .order_by(InventoryStockAdjustment.created_at.desc())
    ).all()


# ===== SYNC CHECK ENDPOINT (lightweight count + max timestamp) =====

@router.get("/{table_name}/sync")
async def sync_check(
    table_name: str,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """
    Return a lightweight summary (row count + latest created_at) so the
    frontend cache can decide whether an incremental fetch is needed.
    """
    model_class = get_model_class(table_name)
    _require_isud_permission(current_user, session, table_name, "read")

    base_stmt = sql_select(func.count()).select_from(model_class.__table__)
    if table_name.lower() not in SYSTEM_TABLES and hasattr(model_class, 'company_id'):
        base_stmt = base_stmt.where(getattr(model_class, 'company_id') == current_user.company_id)
    count_result = session.execute(base_stmt)
    total = count_result.scalar() or 0

    max_created_at = None
    if hasattr(model_class, "created_at"):
        max_stmt = sql_select(func.max(model_class.created_at))
        if table_name.lower() not in SYSTEM_TABLES and hasattr(model_class, 'company_id'):
            max_stmt = max_stmt.where(getattr(model_class, 'company_id') == current_user.company_id)
        max_result = session.execute(max_stmt)
        val = max_result.scalar()
        if val is not None:
            max_created_at = val.isoformat() if hasattr(val, "isoformat") else str(val)

    return {"count": total, "max_created_at": max_created_at}


# ─── [11] SELECT ENDPOINTS (GET) ──────────────────────────────────────────────
@router.get("/{table_name}")
async def select(
    table_name: str,
    request: Request,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    model_class = get_model_class(table_name)
    _require_isud_permission(current_user, session, table_name, "read")

    raw_filters = [(k, v) for k, v in request.query_params.multi_items()]
    if len(raw_filters) > 10:
        raise HTTPException(status_code=400, detail="A maximum of 10 filter parameters is allowed")

    stmt = sql_select(model_class)

    # ── Incremental fetch: _after=<ISO timestamp> ──────────────────
    # Returns only rows whose created_at > the supplied value.
    after_value = None
    user_filters = []
    for k, v in raw_filters:
        if k == "_after":
            after_value = v
        else:
            user_filters.append((k, v))

    if after_value and hasattr(model_class, "created_at"):
        stmt = stmt.where(model_class.created_at > after_value)

    conditions = []
    for column, raw_value in user_filters:
        if column not in model_class.model_fields:
            raise HTTPException(status_code=400, detail=f"Invalid filter column '{column}'")

        col_attr = getattr(model_class, column)

        if isinstance(raw_value, str) and "*" in raw_value:
            conditions.append(col_attr.like(raw_value.replace("*", "%")))
            continue

        value = _coerce_filter_value(model_class, column, raw_value)
        conditions.append(col_attr == value)

    if conditions:
        stmt = stmt.where(and_(*conditions))

    # Auto-filter by company_id for tenant-scoped tables
    if table_name.lower() not in SYSTEM_TABLES and hasattr(model_class, 'company_id'):
        if not current_user.company_id:
            return []
        stmt = stmt.where(getattr(model_class, 'company_id') == current_user.company_id)

    if table_name.lower() in ("schedule", "schedules"):
        stmt = _apply_schedule_visibility_scope(stmt, current_user, session)

    if any(k == "id" for k, _ in user_filters):
        record = session.exec(stmt).first()
        if not record:
            raise HTTPException(status_code=404, detail=f"Record not found in {table_name}")
        return _serialize_record(record, table_name, session)

    records = session.exec(stmt).all()
    return _serialize_records(records, table_name, session)


@router.get("/{table_name}/{record_id}")
async def select_by_id(
    table_name: str,
    record_id: UUID,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    model_class = get_model_class(table_name)
    _require_isud_permission(current_user, session, table_name, "read")

    stmt = sql_select(model_class).where(getattr(model_class, "id") == record_id)
    if table_name.lower() not in SYSTEM_TABLES and hasattr(model_class, 'company_id'):
        if not current_user.company_id:
            raise HTTPException(status_code=404, detail=f"Record not found in {table_name}")
        stmt = stmt.where(getattr(model_class, 'company_id') == current_user.company_id)
    if table_name.lower() in ("schedule", "schedules"):
        stmt = _apply_schedule_visibility_scope(stmt, current_user, session)
    record = session.exec(stmt).first()
    if not record:
        raise HTTPException(status_code=404, detail=f"Record not found in {table_name}")
    return _serialize_record(record, table_name, session)

@router.put("/{table_name}")
async def update(
    table_name: str,
    request: Request,
    record_data: Dict[str, Any],
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    model_class = get_model_class(table_name)
    _guard_managed_inventory_table(model_class)
    _require_isud_permission(current_user, session, table_name, "write")
    _sanitize_contact_verification_fields(model_class, record_data)
    if model_class is Inventory and "quantity" in record_data:
        raise HTTPException(
            status_code=409,
            detail="Inventory quantity must be changed through the audited stock-adjustment workflow.",
        )

    # Prevent changing company_id
    record_data.pop('company_id', None)

    if model_class is Service and "task_automation_json" in record_data:
        record_data["task_automation_json"] = normalize_service_task_automation(
            record_data["task_automation_json"],
            session,
            current_user.company_id or "",
        )

    raw_filters = [(k, v) for k, v in request.query_params.multi_items()]
    if not raw_filters:
        raise HTTPException(status_code=400, detail="Update requires at least one filter (e.g., id=...)")
    if len(raw_filters) > 10:
        raise HTTPException(status_code=400, detail="A maximum of 10 filter parameters is allowed")

    stmt = sql_select(model_class)
    conditions = []
    for column, raw_value in raw_filters:
        if column not in model_class.model_fields:
            raise HTTPException(status_code=400, detail=f"Invalid filter column '{column}'")

        col_attr = getattr(model_class, column)

        if isinstance(raw_value, str) and "*" in raw_value:
            conditions.append(col_attr.like(raw_value.replace("*", "%")))
            continue

        value = _coerce_filter_value(model_class, column, raw_value)
        conditions.append(col_attr == value)

    stmt = stmt.where(and_(*conditions))
    if model_class is Schedule:
        stmt = stmt.with_for_update()
    if table_name.lower() not in SYSTEM_TABLES and hasattr(model_class, 'company_id'):
        if not current_user.company_id:
            raise HTTPException(status_code=404, detail=f"Record not found in {table_name}")
        stmt = stmt.where(getattr(model_class, 'company_id') == current_user.company_id)
    if table_name.lower() in ("schedule", "schedules"):
        stmt = _apply_schedule_visibility_scope(stmt, current_user, session)

    update_many = not any(k == "id" for k, _ in raw_filters)

    if table_name.lower() in ('inventory', 'item', 'items') and 'cost_type' in record_data:
        _normalize_inventory_cost_fields(record_data)

    # Special handling for user table: hash plain password into password_hash
    if table_name.lower() in ('user', 'users') and 'password' in record_data:
        plain_password = record_data.pop('password')
        if plain_password:
            record_data['password_hash'] = User.hash_password(plain_password)

    if update_many:
        records = session.exec(stmt).all()
        if not records:
            raise HTTPException(status_code=404, detail=f"No matching records found in {table_name}")

        low_stock_warnings = []
        for record in records:
            _reset_contact_verification_if_email_changed(record, record_data)
            was_cancelled = isinstance(record, Schedule) and str(record.status or "").lower() == "cancelled"
            for key, value in record_data.items():
                if hasattr(record, key) and key not in ["id", "created_at", "updated_at", "company_id"]:
                    setattr(record, key, value)
            session.add(record)
            if isinstance(record, Schedule):
                low_stock_warnings.extend(
                    _apply_schedule_execution(session, record, current_user.company_id or "")
                )
                sync_service_automation_tasks(
                    session,
                    record,
                    current_user.company_id or "",
                    was_cancelled=was_cancelled,
                )

        session.commit()
        return {"count": len(records), "low_stock_warnings": low_stock_warnings}

    record = session.exec(stmt).first()
    if not record:
        raise HTTPException(status_code=404, detail=f"Record not found in {table_name}")

    _reset_contact_verification_if_email_changed(record, record_data)
    was_cancelled = isinstance(record, Schedule) and str(record.status or "").lower() == "cancelled"
    for key, value in record_data.items():
        if hasattr(record, key) and key not in ["id", "created_at", "updated_at", "company_id"]:
            setattr(record, key, value)

    low_stock_warnings = []
    if isinstance(record, Schedule):
        low_stock_warnings = _apply_schedule_execution(
            session,
            record,
            current_user.company_id or "",
        )
        sync_service_automation_tasks(
            session,
            record,
            current_user.company_id or "",
            was_cancelled=was_cancelled,
        )

    session.add(record)
    session.commit()
    session.refresh(record)
    result = _serialize_record(record, table_name, session)
    if low_stock_warnings:
        result["low_stock_warnings"] = low_stock_warnings
    return result

# ─── [12] DELETE ENDPOINT ──────────────────────────────────────────────────────

def _cascade_delete(session: Session, table_name: str, record_id: UUID, record) -> None:
    """
    Remove or nullify all FK-dependent rows before deleting the parent record,
    so that no FK-constraint violation is raised.

    Rules:
    • Rows whose entire meaning is tied to the deleted parent  → delete them.
    • Rows that belong to another entity but reference this one via an optional FK
      → set that FK column to NULL so the row survives.
    • Shared/historical data (sale transactions, documents owned by others, etc.)
      → only nullify the reference, never delete the other entity.
    """
    tn = table_name.lower()

    def _del(model, **filters):
        """Delete all rows of `model` matching given column=value filters."""
        for k in filters:
            if not hasattr(model, k):
                return
        rows = session.exec(
            sql_select(model).where(
                and_(*[getattr(model, k) == v for k, v in filters.items()])
            )
        ).all()
        for r in rows:
            session.delete(r)

    def _null(model, filter_col: str, filter_val, null_col: str):
        """Set null_col = None on all rows of `model` where filter_col = filter_val."""
        if not hasattr(model, filter_col) or not hasattr(model, null_col):
            return
        rows = session.exec(
            sql_select(model).where(getattr(model, filter_col) == filter_val)
        ).all()
        for r in rows:
            setattr(r, null_col, None)
            session.add(r)

    # ── INVENTORY ────────────────────────────────────────────────────────────
    if tn == "inventory":
        iid = record_id
        # Owned sub-records: delete entirely
        _del(InventoryCost,               inventory_id=iid)
        _del(InventoryImage,              inventory_id=iid)
        _del(AssetUnit,                   inventory_id=iid)
        _del(InventoryFeature,            inventory_id=iid)
        _del(InventoryFeatureOptionData,  inventory_id=iid)
        _del(InventoryFeatureCombination, inventory_id=iid)
        _del(ProcurementOrderLine,        inventory_id=iid)
        _del(ProductResource,             inventory_id=iid)
        _del(ProductResource,             resource_id=iid)
        _del(ProductAsset,                inventory_id=iid)
        _del(ProductAsset,                asset_id=iid)
        _del(ProductLocation,             inventory_id=iid)
        _del(ProductLocation,             location_id=iid)
        _del(MixConfig,                   inventory_id=iid)
        _del(MixComponent,                mix_id=iid)
        _del(MixComponent,                component_id=iid)
        _del(BundleComponent,             bundle_id=iid)
        _del(BundleComponent,             component_id=iid)
        _del(ClientCartItem,              item_id=iid)
        # Cross-entity links: delete the *link* row, the service/product survives
        _del(ServiceResource,  inventory_id=iid)
        _del(ServiceAsset,     inventory_id=iid)
        _del(ServiceLocation,  inventory_id=iid)

    # ── SERVICE ──────────────────────────────────────────────────────────────
    elif tn == "service":
        sid = record_id
        _del(ServiceResource, service_id=sid)
        _del(ServiceAsset,    service_id=sid)
        _del(ServiceEmployee, service_id=sid)
        _del(ServiceLocation, service_id=sid)
        _del(ServiceRecipe,   service_id=sid)
        # Schedules/inventory keep their records but lose the service FK reference
        _null(Schedule,   "service_id", sid, "service_id")
        _null(Inventory,  "service_id", sid, "service_id")

    # ── CLIENT ───────────────────────────────────────────────────────────────
    elif tn in ("client", "clients"):
        cid = record_id
        _del(ClientMembership, client_id=cid)
        _null(Schedule, "client_id", cid, "client_id")
        _del(ScheduleAttendee, client_id=cid)
        _del(ClientCartItem,   client_id=cid)
        _null(SaleTransaction, "client_id", cid, "client_id")

    # ── MEMBERSHIP ──────────────────────────────────────────────────────────
    elif tn in ("membership", "memberships"):
        _del(ClientMembership, membership_id=record_id)

    # ── SCHEDULE ─────────────────────────────────────────────────────────────
    elif tn in ("schedule", "schedules"):
        scid = record_id
        _del(ScheduleAttendee,  schedule_id=scid)
        _del(ScheduleDocument,  schedule_id=scid)
        _null(Schedule,         "parent_schedule_id", scid, "parent_schedule_id")
        _null(SaleTransaction,  "schedule_id", scid, "schedule_id")

    # ── DOCUMENT ─────────────────────────────────────────────────────────────
    elif tn in ("document", "documents"):
        did = record_id
        # File cleanup is handled by the caller before this function
        _del(DocumentBlob,       document_id=did)
        _del(DocumentAssignment, document_id=did)
        _del(ScheduleDocument,   document_id=did)
        _null(ChatMessage, "document_id", did, "document_id")

    # ── USER / EMPLOYEE ──────────────────────────────────────────────────────
    elif tn in ("user", "users"):
        uid = record_id
        _del(UserPermission,    user_id=uid)
        _del(ScheduleAttendee,  user_id=uid)
        _del(Attendance,        user_id=uid)
        _del(LeaveRequest,      user_id=uid)
        _del(OnboardingRequest, user_id=uid)
        _del(OffboardingRequest, user_id=uid)
        _del(PaySlip,           employee_id=uid)
        # ChatMessage sender_id / receiver_id are NOT NULL — delete the messages
        _del(ChatMessage, sender_id=uid)
        _del(ChatMessage, receiver_id=uid)
        # Self-referential: clear reports_to for direct reports
        _null(User, "reports_to", uid, "reports_to")

    # ── SALE TRANSACTION ─────────────────────────────────────────────────────
    elif tn in ("sale_transaction",):
        _del(SaleTransactionItem, sale_transaction_id=record_id)

    # ── DESCRIPTIVE FEATURE ──────────────────────────────────────────────────
    elif tn in ("descriptive_feature",):
        _del(InventoryFeatureOptionData, feature_id=record_id)
        _del(InventoryFeature,           feature_id=record_id)
        _del(FeatureOption,              feature_id=record_id)

    # ── FEATURE OPTION ───────────────────────────────────────────────────────
    elif tn in ("feature_option",):
        _del(InventoryFeatureOptionData, option_id=record_id)

    # ── DOCUMENT CATEGORY ────────────────────────────────────────────────────
    elif tn in ("document_category",):
        _null(Document, "category_id", record_id, "category_id")

    # ── MANAGED STATUS LOOKUPS ───────────────────────────────────────────────
    elif tn in ("document_status",):
        _null(Document, "status_id", record_id, "status_id")

    elif tn in ("client_status",):
        _null(Client, "status_id", record_id, "status_id")

    elif tn in ("employee_status",):
        _null(User, "status_id", record_id, "status_id")


@router.delete("/{table_name}/{record_id}")
async def delete_by_id(
    table_name: str,
    record_id: UUID,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    model_class = get_model_class(table_name)
    _guard_managed_inventory_table(model_class)
    _require_isud_permission(current_user, session, table_name, "delete")

    stmt = sql_select(model_class).where(getattr(model_class, "id") == record_id)
    if table_name.lower() not in SYSTEM_TABLES and hasattr(model_class, 'company_id'):
        if not current_user.company_id:
            raise HTTPException(status_code=404, detail=f"Record not found in {table_name}")
        stmt = stmt.where(getattr(model_class, 'company_id') == current_user.company_id)
    if table_name.lower() in ("schedule", "schedules"):
        stmt = _apply_schedule_visibility_scope(stmt, current_user, session)
    record = session.exec(stmt).first()
    if not record:
        raise HTTPException(status_code=404, detail=f"Record not found in {table_name}")

    before_json = _serialize_row_to_json(record)
    entity_title = _extract_entity_title(record, table_name)

    if isinstance(record, Schedule):
        original_status = record.status
        record.status = "cancelled"
        release_schedule_assets(session, record.id)
        sync_service_automation_tasks(session, record, current_user.company_id or "")
        record.status = original_status

    # Remove file from disk before the DB transaction for document deletes
    if table_name.lower() in ("document", "documents"):
        if hasattr(record, "file_path") and record.file_path:
            delete_document_file(record.file_path, UPLOAD_DIR)

    # Cascade-delete / nullify all FK-dependent rows first
    _cascade_delete(session, table_name, record_id, record)

    session.delete(record)
    try:
        session.commit()
    except Exception as e:
        session.rollback()
        raise HTTPException(status_code=500, detail=f"Delete failed: {str(e)}")

    _record_undo_action(
        session=session,
        user_id=current_user.id,
        action_type="DELETE",
        table_name=table_name,
        record_id=str(record_id),
        entity_title=entity_title,
        before_state=before_json,
    )
    session.commit()

    return {"count": 1}


# ─── [13] INVENTORY IMAGE MANAGEMENT ENDPOINTS ────────────────────────────────
# ===== INVENTORY IMAGE MANAGEMENT ENDPOINTS =====

router.include_router(inventory_images_router)
router.include_router(inventory_stock_adjustments_router)