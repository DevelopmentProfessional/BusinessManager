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
#   [3]  Serializer Compatibility       — aliases imported from isud_serialization
#   [4]  Model Discovery / Mapping      — _MODEL_MAPPING_CACHE, _build_model_mapping,
#                                         get_model_mapping, get_model_class
#   [5]  Router Definition              — APIRouter instantiation
#   [6]  Filter Coercion Helper         — _coerce_filter_value
#   [7]  Insert Endpoints               — POST /{table_name}/insert (multipart/JSON),
#                                         POST /{table_name} (JSON-only)
#   [8]  Update Endpoints               — PUT /{table_name}/{id}, PUT /{table_name}
#   [9]  Special Endpoints              — GET /inventory/locations,
#                                         GET /{table_name}/sync
#  [10]  Select Endpoints (GET)         — GET /{table_name}, GET /{table_name}/{id}
#  [11]  Delete Endpoint                — DELETE /{table_name}/{id}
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
#   2026-12-08 | GitHub Copilot | Move generic response serialization into a focused module
#   2026-12-08 | GitHub Copilot | Delegate the legacy document blob transaction to shared storage
# ============================================================

# ─── [1] IMPORTS ───────────────────────────────────────────────────────────────
import os
import inspect
import logging
import json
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
from application.document_lifecycle import (
    delete_document_dependencies,
    prepare_document_upload,
)
from application.asset_units import InvalidAssetUnitAssignment, create_initial_asset_units
from application.client_memberships import sync_client_memberships
from application.schedule_execution import apply_schedule_execution
from application.service_memberships import (
    sync_service_subscription_membership as apply_service_subscription_membership,
)
from application.sale_payment_webhooks import (
    SalePaymentPersistenceError,
    apply_sale_payment_event,
)
from application.supplier_products import (
    SupplierNotFound,
    save_inventory_supplier_product,
)
from application.sale_checkout import (
    create_sale_checkout_session as create_sale_checkout,
)
from application.undo_actions import record_undo_action
from application.undo_execution import undo_last_action as execute_last_undo_action
from domain.contact_verification import (
    invalidate_contact_verification_on_email_change,
    strip_untrusted_contact_verification_fields,
)
from domain.asset_units import InvalidAssetUnitsPayload, normalize_asset_units_payload
from domain.inventory_purchase import (
    InvalidInventoryPurchaseDetails,
    normalize_inventory_cost_fields,
    validate_inventory_purchase_details,
)
from domain.crud_permissions import resolve_generic_crud_permission_pages
from domain.stripe_payments import (
    resolve_stripe_checkout_base_url,
    resolve_stripe_payment_settings,
)
from domain.supplier_products import InvalidSupplierProductInput
from domain.inventory_quantities import (
    InvalidInventoryQuantity,
    validate_inventory_creation_quantities,
    validate_inventory_min_stock_level,
)
from infrastructure.document_lifecycle import SqlModelDocumentDeletionRepository
from infrastructure.document_storage import (
    LocalDocumentUploadStorage,
    commit_document_blob_copy,
    delete_document_file,
)
from infrastructure.asset_units import SqlModelAssetUnitRepository
from infrastructure.cascade_deletions import SqlModelCascadeDeletionRepository
from infrastructure.client_memberships import SqlModelClientMembershipRepository
from infrastructure.supplier_products import SqlModelInventorySupplierRepository
from infrastructure.service_memberships import SqlModelServiceMembershipRepository
from infrastructure.sale_payment_webhooks import SqlModelSalePaymentWebhookRepository
from infrastructure.schedule_execution import SqlModelScheduleExecutionRepository
from infrastructure.stripe_checkout import (
    SqlModelSaleCheckoutSettingsRepository,
    StripeSaleCheckoutGateway,
)
from infrastructure.stripe_webhooks import (
    InvalidStripeWebhookSignature,
    MissingStripeSignature,
    SqlModelStripeWebhookVerifier,
)
from infrastructure.undo_actions import SqlModelUndoActionRepository
from infrastructure.undo_execution import SqlModelUndoExecutionRepository
from inventory_sales import consume_sale_transaction_inventory as _consume_sale_transaction_inventory
from models import *
from routers.auth import SECRET_KEY, get_current_user, get_current_company_id, get_user_permissions_list, has_page_permission
from routers.inventory_images import router as inventory_images_router
from routers.inventory_stock_adjustments import (
    _require_stock_adjustment_permission,
    adjust_inventory_stock,
    router as inventory_stock_adjustments_router,
)
from routers.isud_serialization import (
    READ_SCHEMA_MAP,
    _client_membership_payload,
    _serialize_clients_batch,
    _serialize_record,
    _serialize_records,
    _serialize_row_to_json,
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
from service_appointments import release_schedule_assets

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
        strip_untrusted_contact_verification_fields(record_data)


def _reset_contact_verification_if_email_changed(record, record_data: Dict[str, Any]) -> None:
    if not isinstance(record, (Client, Supplier)):
        return
    invalidate_contact_verification_on_email_change(record, record_data)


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
    return apply_schedule_execution(
        SqlModelScheduleExecutionRepository(session),
        schedule,
        company_id,
    )


def _get_company_stripe_settings(session: Session, company_id: str | None) -> dict:
    if not company_id:
        return resolve_stripe_payment_settings(None).as_legacy_dict()

    settings = session.exec(
        sql_select(AppSettings).where(AppSettings.company_id == company_id)
    ).first()
    return resolve_stripe_payment_settings(settings).as_legacy_dict()


def _resolve_stripe_checkout_base_url(request: Request) -> str:
    return resolve_stripe_checkout_base_url(
        request.headers.get("origin"),
        os.getenv("APP_WEB_URL", "https://app.vadpivi.com"),
    )


def _create_sale_checkout_session(record: SQLModel, request: Request, session: Session) -> tuple[str, str | None]:
    return create_sale_checkout(
        SqlModelSaleCheckoutSettingsRepository(session),
        StripeSaleCheckoutGateway(),
        record,
        request.headers.get("origin"),
        os.getenv("APP_WEB_URL", "https://app.vadpivi.com"),
    )


def _construct_stripe_event(payload: bytes, stripe_signature: str | None, session: Session):
    verifier = SqlModelStripeWebhookVerifier(session)
    try:
        return verifier.construct_event(
            payload,
            stripe_signature,
            os.getenv("STRIPE_WEBHOOK_SECRET", ""),
        )
    except MissingStripeSignature as exc:
        raise HTTPException(status_code=400, detail="Missing Stripe signature header.") from exc
    except InvalidStripeWebhookSignature as exc:
        raise HTTPException(status_code=400, detail="Invalid webhook signature.") from exc


def _normalize_inventory_cost_fields(record_data: Dict[str, Any], apply_default_purchase_date: bool = False) -> None:
    normalize_inventory_cost_fields(record_data, apply_default_purchase_date)


def _normalize_asset_units_payload(asset_units: Any) -> list[Dict[str, Any]]:
    try:
        return normalize_asset_units_payload(asset_units)
    except InvalidAssetUnitsPayload as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _validate_asset_unit_employee_assignment(session: Session, employee_id: Optional[UUID], company_id: str) -> None:
    if employee_id is None:
        return
    if not SqlModelAssetUnitRepository(session).employee_belongs_to_company(employee_id, company_id):
        raise HTTPException(status_code=400, detail="Assigned employee is invalid for this company")


def _validate_inventory_purchase_details(record_data: Dict[str, Any]) -> None:
    try:
        validate_inventory_purchase_details(record_data)
    except InvalidInventoryPurchaseDetails as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _validate_inventory_creation_quantities(record: Inventory) -> None:
    try:
        validate_inventory_creation_quantities(
            record.type,
            record.quantity,
            record.min_stock_level,
        )
    except InvalidInventoryQuantity as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _validate_inventory_min_stock_level(inventory_type: Optional[str], value: Optional[Any]) -> None:
    try:
        validate_inventory_min_stock_level(inventory_type, value)
    except InvalidInventoryQuantity as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _create_initial_asset_units_for_inventory(
    session: Session,
    inventory_record: Inventory,
    company_id: str,
    provided_units: Any,
) -> None:
    try:
        create_initial_asset_units(
            SqlModelAssetUnitRepository(session),
            inventory_record,
            company_id,
            provided_units,
        )
    except (InvalidAssetUnitAssignment, InvalidAssetUnitsPayload) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _resolve_permission_pages(table_name: str, action: str = "read") -> set[str]:
    return resolve_generic_crud_permission_pages(table_name, action)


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

# ─── [4] SERIALIZATION HELPERS ────────────────────────────────────────────────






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
    apply_service_subscription_membership(
        SqlModelServiceMembershipRepository(session),
        service,
        company_id,
    )


def _sync_client_memberships(
    session: Session,
    client_id: UUID,
    membership_ids: Optional[list[UUID]],
    company_id: Optional[str],
) -> None:
    sync_client_memberships(
        SqlModelClientMembershipRepository(session),
        client_id,
        membership_ids,
        company_id,
    )


def _save_inventory_supplier_product(
    session: Session,
    inventory: Inventory,
    data: dict,
    company_id: str,
) -> None:
    try:
        save_inventory_supplier_product(
            SqlModelInventorySupplierRepository(session),
            inventory,
            data,
            company_id,
        )
    except SupplierNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidSupplierProductInput as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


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


def _extract_entity_title(record: Any, table_name: str) -> str:
    """Derive human-friendly entity name from a record."""
    for field in ("name", "title", "po_number", "original_filename", "filename", "username", "first_name", "description"):
        val = getattr(record, field, None)
        if val:
            if field == "first_name" and getattr(record, "last_name", None):
                return f"{val} {getattr(record, 'last_name')}"
            return str(val)
    return table_name.rstrip("s").replace("_", " ").capitalize()




def _record_undo_action(
    session: Session,
    user_id: UUID,
    action_type: str,
    table_name: str,
    record_id: str,
    entity_title: Optional[str] = None,
    before_state: Optional[str] = None,
) -> None:
    """Compatibility adapter for undo recording in generic CRUD."""
    record_undo_action(
        SqlModelUndoActionRepository(session),
        user_id=user_id,
        action_type=action_type,
        table_name=table_name,
        record_id=record_id,
        entity_title=entity_title,
        before_state=before_state,
    )


@router.post("/undo")
def undo_last_action(
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """
    Undo the user's most recent database action (insert, update, delete).
    Maintains a maximum of 10 actions per user.
    """
    repository = SqlModelUndoExecutionRepository(session, get_model_class)
    return execute_last_undo_action(repository, current_user.id, current_user.company_id)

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
            prepared_upload = prepare_document_upload(
                LocalDocumentUploadStorage(UPLOAD_DIR),
                metadata=record_data,
                original_filename=uploaded_file.filename,
                content_type=uploaded_file.content_type,
                content=contents,
            )
            record_data = dict(prepared_upload.metadata)
            _file_bytes = prepared_upload.content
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
    if isinstance(record, Inventory):
        _validate_inventory_creation_quantities(record)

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

    # Capture the response before the blob transaction can expire the record.
    result = _serialize_record(record, table_name, session)

    if _file_bytes is not None:
        commit_document_blob_copy(session, record.id, _file_bytes)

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
    repository = SqlModelSalePaymentWebhookRepository(
        session,
        receipt_sender=lambda sale: _send_sale_receipt_email(session, sale),
        inventory_consumer=lambda sale_id: _consume_sale_transaction_inventory(session, sale_id),
    )
    try:
        apply_sale_payment_event(repository, event["type"], payload_obj)
    except SalePaymentPersistenceError as exc:
        logger.exception("Failed to persist sale payment status.")
        raise HTTPException(
            status_code=500,
            detail="Failed to persist sale payment status.",
        ) from exc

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
        _validate_inventory_min_stock_level(record.type, record_data["min_stock_level"])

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
    """Compatibility adapter for entity-specific dependent-row cleanup."""
    if table_name.lower() in ("document", "documents"):
        delete_document_dependencies(
            SqlModelDocumentDeletionRepository(session),
            record_id,
        )
        return
    SqlModelCascadeDeletionRepository(session).delete_dependencies(table_name, record_id)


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