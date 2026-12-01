import json
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlmodel import Session, select

try:
    from database import get_session
    from models import (
        CompanyPaymentTerminalConfig,
        CompanyPaymentTerminalConfigCreate,
        CompanyPaymentTerminalConfigRead,
        CompanyPaymentTerminalConfigUpdate,
        User,
        UserRole,
    )
    from payment_security import decrypt_details, encrypt_details
    from payment_terminal_catalog import PAYMENT_TERMINAL_CATALOG, get_catalog_item
    from routers.auth import get_current_user, get_user_permissions_list
except ModuleNotFoundError:
    from database import get_session
    from models import (
        CompanyPaymentTerminalConfig,
        CompanyPaymentTerminalConfigCreate,
        CompanyPaymentTerminalConfigRead,
        CompanyPaymentTerminalConfigUpdate,
        User,
        UserRole,
    )
    from payment_security import decrypt_details, encrypt_details
    from payment_terminal_catalog import PAYMENT_TERMINAL_CATALOG, get_catalog_item
    from routers.auth import get_current_user, get_user_permissions_list


router = APIRouter()
SUPPORTED_ENVIRONMENTS = {"test", "live"}
PROHIBITED_CONFIG_KEYS = {
    "card_number",
    "pan",
    "cvv",
    "cvc",
    "security_code",
    "card_security_code",
}


def _company_id(user: User) -> str:
    return str(user.company_id or "").strip()


def _can_manage_configs(user: User, session: Session) -> bool:
    role = getattr(user.role, "value", user.role)
    if str(role).lower() == UserRole.ADMIN.value:
        return True
    permissions = set(get_user_permissions_list(user, session))
    return "payments:admin" in permissions


def _require_company_admin(user: User, session: Session) -> str:
    company_id = _company_id(user)
    if not company_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="A company is required to manage payment terminals.")
    if not _can_manage_configs(user, session):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Payment terminal configuration access is not permitted.")
    return company_id


def _validated_configuration(configuration: dict | None, catalog_item: dict) -> dict[str, str]:
    if configuration is None:
        return {}
    if not isinstance(configuration, dict):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Terminal configuration must be an object.")

    field_map = {field["key"]: field for field in catalog_item["configuration_fields"]}
    keys = {str(key).strip().lower() for key in configuration}
    if keys & PROHIBITED_CONFIG_KEYS:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Card numbers and security codes must never be stored.")

    unknown_fields = set(configuration) - set(field_map)
    if unknown_fields:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Configuration contains fields not supported for this terminal type.")

    validated = {}
    for key, value in configuration.items():
        if value is None:
            continue
        if not isinstance(value, str):
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"{field_map[key]['label']} must be text.")
        normalized = value.strip()
        if len(normalized) > 2048:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"{field_map[key]['label']} is too long.")
        if normalized:
            validated[key] = normalized
    return validated


def _encrypt_configuration(configuration: dict[str, str]) -> str:
    try:
        return encrypt_details(configuration)
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Payment terminal encryption is unavailable. Configure PAYMENT_DATA_ENCRYPTION_KEY.",
        ) from exc


def _read_config(record: CompanyPaymentTerminalConfig) -> CompanyPaymentTerminalConfigRead:
    return CompanyPaymentTerminalConfigRead(
        id=record.id,
        provider_id=record.provider_id,
        device_id=record.device_id,
        label=record.label,
        environment=record.environment,
        configured_fields=json.loads(record.configured_fields_json or "[]"),
        status=record.status,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


@router.get("/payment-terminals/catalog", response_model=list[dict])
def list_payment_terminal_catalog(
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    _require_company_admin(current_user, session)
    return PAYMENT_TERMINAL_CATALOG


@router.get("/payment-terminals", response_model=list[CompanyPaymentTerminalConfigRead])
def list_payment_terminal_configs(
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    company_id = _require_company_admin(current_user, session)
    records = session.exec(
        select(CompanyPaymentTerminalConfig)
        .where(CompanyPaymentTerminalConfig.company_id == company_id)
        .order_by(CompanyPaymentTerminalConfig.created_at)
    ).all()
    return [_read_config(record) for record in records]


@router.post(
    "/payment-terminals",
    response_model=CompanyPaymentTerminalConfigRead,
    status_code=status.HTTP_201_CREATED,
)
def create_payment_terminal_config(
    data: CompanyPaymentTerminalConfigCreate,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    company_id = _require_company_admin(current_user, session)
    catalog_item = get_catalog_item(data.provider_id, data.device_id)
    if not catalog_item:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Choose a terminal type from the supported catalog.")
    label = data.label.strip()
    if not label or len(label) > 120:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Terminal label must contain 1 to 120 characters.")
    environment = data.environment.strip().lower()
    if environment not in SUPPORTED_ENVIRONMENTS:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Environment must be test or live.")

    configuration = _validated_configuration(data.configuration, catalog_item)
    record = CompanyPaymentTerminalConfig(
        company_id=company_id,
        provider_id=data.provider_id,
        device_id=data.device_id,
        label=label,
        environment=environment,
        encrypted_config=_encrypt_configuration(configuration),
        configured_fields_json=json.dumps(sorted(configuration)),
        status="configuration_only",
    )
    session.add(record)
    session.commit()
    session.refresh(record)
    return _read_config(record)


@router.put("/payment-terminals/{config_id}", response_model=CompanyPaymentTerminalConfigRead)
def update_payment_terminal_config(
    config_id: UUID,
    data: CompanyPaymentTerminalConfigUpdate,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    company_id = _require_company_admin(current_user, session)
    record = session.exec(
        select(CompanyPaymentTerminalConfig).where(
            CompanyPaymentTerminalConfig.id == config_id,
            CompanyPaymentTerminalConfig.company_id == company_id,
        )
    ).first()
    if not record:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment terminal configuration not found.")

    values = data.model_dump(exclude_unset=True)
    if "label" in values:
        label = (values["label"] or "").strip()
        if not label or len(label) > 120:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Terminal label must contain 1 to 120 characters.")
        record.label = label
    if "environment" in values:
        environment = (values["environment"] or "").strip().lower()
        if environment not in SUPPORTED_ENVIRONMENTS:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Environment must be test or live.")
        record.environment = environment
    if "configuration" in values and values["configuration"] is not None:
        catalog_item = get_catalog_item(record.provider_id, record.device_id)
        if not catalog_item:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This terminal type is no longer in the supported catalog.")
        updates = _validated_configuration(values["configuration"], catalog_item)
        try:
            configuration = decrypt_details(record.encrypted_config)
        except RuntimeError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Saved terminal credentials could not be decrypted. Verify PAYMENT_DATA_ENCRYPTION_KEY.",
            ) from exc
        configuration.update(updates)
        record.encrypted_config = _encrypt_configuration(configuration)
        record.configured_fields_json = json.dumps(sorted(configuration))

    record.updated_at = datetime.utcnow()
    session.add(record)
    session.commit()
    session.refresh(record)
    return _read_config(record)


@router.delete("/payment-terminals/{config_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_payment_terminal_config(
    config_id: UUID,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    company_id = _require_company_admin(current_user, session)
    record = session.exec(
        select(CompanyPaymentTerminalConfig).where(
            CompanyPaymentTerminalConfig.id == config_id,
            CompanyPaymentTerminalConfig.company_id == company_id,
        )
    ).first()
    if not record:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment terminal configuration not found.")
    session.delete(record)
    session.commit()
