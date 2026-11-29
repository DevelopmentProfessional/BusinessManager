"""
Company Registration Router
=============================
Public-facing company registration + admin approval endpoints.

Endpoints:
  POST /company-registration/register                       — Submit registration (pending)
  GET  /company-registration/status                         — Database health check
  GET  /company-registration/companies                      — List all companies
  PATCH /company-registration/companies/{company_id}/status — Approve or deny a company
"""

import os
import json
import secrets
import logging
import smtplib
import ssl
from email.message import EmailMessage

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from sqlmodel import Session, select, text
from pydantic import BaseModel
from typing import List, Optional
from uuid import UUID
from datetime import datetime
import bcrypt

try:
    import boto3
    from botocore.exceptions import BotoCoreError, ClientError
except ModuleNotFoundError:
    boto3 = None

    class BotoCoreError(Exception):
        pass

    class ClientError(Exception):
        pass

try:
    from database import get_session
    from models import Company, User, UserRole, ClientMembership, Membership
    from company_scaffold import seed_company_scaffold
    from company_scaffold import seed_document_templates_for_all_companies
    from user_errors import list_company_errors, record_user_error, technical_error_detail
except ModuleNotFoundError:
    from database import get_session
    from models import Company, User, UserRole, ClientMembership, Membership
    from company_scaffold import seed_company_scaffold
    from company_scaffold import seed_document_templates_for_all_companies
    from user_errors import list_company_errors, record_user_error, technical_error_detail

router = APIRouter(prefix="/company-registration", tags=["company-registration"])
basic_auth = HTTPBasic()
optional_basic_auth = HTTPBasic(auto_error=False)
logger = logging.getLogger(__name__)


class CompanyRegistrationRequest(BaseModel):
    company_id: str
    company_name: str
    company_email: Optional[str] = None
    company_phone: Optional[str] = None
    company_address: Optional[str] = None
    business_category: Optional[str] = None
    admin_username: str
    admin_password: str
    admin_first_name: str = "Admin"
    admin_last_name: str = "User"
    admin_email: Optional[str] = None


class CompanyRegistrationResponse(BaseModel):
    ok: bool
    company_id: str
    company_name: str
    admin_username: str
    business_category: Optional[str] = None
    message: Optional[str] = None


class DatabaseStatus(BaseModel):
    ok: bool
    connected: bool
    message: str


class CompanyInfo(BaseModel):
    company_id: str
    name: str
    company_email: Optional[str] = None
    company_phone: Optional[str] = None
    company_address: Optional[str] = None
    business_category: Optional[str] = None
    is_active: bool
    registration_status: Optional[str] = "approved"
    registration_notes: Optional[str] = None
    access_status: str = "active"
    disabled_at: Optional[datetime] = None
    disabled_by: Optional[str] = None
    disabled_reason: Optional[str] = None
    employee_count: Optional[int] = None
    active_subscription_count: int = 0
    pending_subscription_count: int = 0
    subscription_plan: str = "none"
    subscription_features: List[str] = []
    client_portal_enabled: bool = False


class CompanyStatusUpdate(BaseModel):
    status: Optional[str] = None           # "approved" | "denied"
    notes: Optional[str] = None
    business_category: Optional[str] = None


class CompanyAccessUpdate(BaseModel):
    reason: Optional[str] = None


class CompanyUpdate(BaseModel):
    name: Optional[str] = None
    company_email: Optional[str] = None
    company_phone: Optional[str] = None
    company_address: Optional[str] = None
    business_category: Optional[str] = None
    timezone: Optional[str] = None
    registration_notes: Optional[str] = None


class CompanySubscriptionUpdate(BaseModel):
    subscription_plan: str = "none"
    subscription_features: List[str] = []
    client_portal_enabled: bool = False


SUBSCRIPTION_FEATURES = {
    "client_portal",
    "clients",
    "inventory",
    "sales",
    "schedule",
    "services",
    "employees",
    "attendance",
    "tasks",
    "leave",
    "insurance",
    "reports",
    "documents",
    "templates",
    "payments",
    "workflows",
}


class CompanyUserInfo(BaseModel):
    id: str
    company_id: Optional[str] = None
    username: str
    email: Optional[str] = None
    first_name: str
    last_name: str
    role: str
    is_active: bool
    is_locked: bool
    force_password_reset: bool


class CompanyUserCredentialsUpdate(BaseModel):
    username: Optional[str] = None
    password: Optional[str] = None
    force_password_reset: Optional[bool] = None


class CompanyErrorInfo(BaseModel):
    id: str
    company_id: Optional[str] = None
    request_id: Optional[str] = None
    operation: str
    code: str
    severity: str
    message: str
    technical_detail: Optional[str] = None
    solution_url: Optional[str] = None
    created_at: str


# ─── HELPERS ──────────────────────────────────────────────────────────────────

def hash_password(password: str) -> str:
    """Hash password with bcrypt."""
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def send_pending_registration_email(
    company_name: str,
    company_id: str,
    recipients: List[str],
) -> bool:
    recipients = [address.strip() for address in recipients if (address or "").strip()]
    if not recipients:
        return False

    ses_sender = (
        (os.getenv("AWS_SES_FROM_EMAIL") or "").strip()
        or (os.getenv("SMTP_FROM_EMAIL") or "").strip()
        or "no-reply@vadpivi.com"
    )
    ses_region = (os.getenv("AWS_SES_REGION") or os.getenv("AWS_REGION") or "us-east-1").strip()

    if boto3 is not None and ses_sender:
        text_body = "\n".join(
            [
                "Hello,",
                "",
                f"Your company registration for {company_name} ({company_id}) has been received.",
                "",
                "Status: Pending approval",
                "",
                "We will notify you once the registration has been reviewed and approved.",
                "",
                "BusinessManager",
            ]
        )
        html_body = "".join(
            [
                "<p>Hello,</p>",
                f"<p>Your company registration for <strong>{company_name}</strong> ({company_id}) has been received.</p>",
                "<p><strong>Status:</strong> Pending approval</p>",
                "<p>We will notify you once the registration has been reviewed and approved.</p>",
                "<p>BusinessManager</p>",
            ]
        )

        try:
            client = boto3.client("sesv2", region_name=ses_region)
            for recipient in recipients:
                client.send_email(
                    FromEmailAddress=ses_sender,
                    Destination={"ToAddresses": [recipient]},
                    Content={
                        "Simple": {
                            "Subject": {"Data": f"{company_name} registration is pending approval"},
                            "Body": {
                                "Text": {"Data": text_body},
                                "Html": {"Data": html_body},
                            },
                        }
                    },
                )
            return True
        except (BotoCoreError, ClientError, Exception):
            logger.exception("Failed to send company registration pending email through SES")

    smtp_host = (os.getenv("SMTP_HOST") or "").strip()
    if not smtp_host:
        return False

    sender = (
        (os.getenv("SMTP_FROM_EMAIL") or "").strip()
        or (os.getenv("SMTP_USERNAME") or "").strip()
        or ses_sender
    )
    smtp_port = int((os.getenv("SMTP_PORT") or "587").strip())
    smtp_username = (os.getenv("SMTP_USERNAME") or "").strip()
    smtp_password = os.getenv("SMTP_PASSWORD") or ""
    use_ssl = (os.getenv("SMTP_USE_SSL") or "").strip().lower() in {"1", "true", "yes", "on"}
    use_tls = (os.getenv("SMTP_USE_TLS") or "true").strip().lower() in {"1", "true", "yes", "on"}

    msg = EmailMessage()
    msg["Subject"] = f"{company_name} registration is pending approval"
    msg["From"] = sender
    msg["To"] = ", ".join(recipients)
    msg.set_content(
        "\n".join(
            [
                f"Hello,",
                "",
                f"Your company registration for {company_name} ({company_id}) has been received.",
                "",
                "Status: Pending approval",
                "",
                "We will notify you once the registration has been reviewed and approved.",
                "",
                "BusinessManager",
            ]
        )
    )

    try:
        if use_ssl:
            with smtplib.SMTP_SSL(smtp_host, smtp_port, context=ssl.create_default_context(), timeout=20) as server:
                if smtp_username:
                    server.login(smtp_username, smtp_password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(smtp_host, smtp_port, timeout=20) as server:
                if use_tls:
                    server.starttls(context=ssl.create_default_context())
                if smtp_username:
                    server.login(smtp_username, smtp_password)
                server.send_message(msg)
        return True
    except Exception:
        logger.exception("Failed to send company registration pending email")
        return False


def require_company_creation_auth(
    credentials: HTTPBasicCredentials = Depends(basic_auth),
):
    expected_username = os.getenv("COMPANY_CREATION_ADMIN_USERNAME", "")
    expected_password = os.getenv("COMPANY_CREATION_ADMIN_PASSWORD", "")

    username_ok = secrets.compare_digest(credentials.username, expected_username)
    password_ok = secrets.compare_digest(credentials.password, expected_password)

    if not (username_ok and password_ok):
        raise HTTPException(
            status_code=401,
            detail="Invalid company creation credentials",
            headers={"WWW-Authenticate": "Basic"},
        )

    return credentials.username


def _is_company_creation_admin(credentials: Optional[HTTPBasicCredentials]) -> bool:
    if credentials is None:
        return False
    expected_username = os.getenv("COMPANY_CREATION_ADMIN_USERNAME", "")
    expected_password = os.getenv("COMPANY_CREATION_ADMIN_PASSWORD", "")
    return secrets.compare_digest(credentials.username, expected_username) and secrets.compare_digest(credentials.password, expected_password)


def _request_id(request: Request) -> Optional[str]:
    return getattr(request.state, "request_id", None)


def _error_headers(request: Request) -> dict[str, str]:
    request_id = _request_id(request)
    return {"X-Request-ID": request_id} if request_id else {}


# ─── ENDPOINTS ────────────────────────────────────────────────────────────────

@router.post("/register", response_model=CompanyRegistrationResponse)
def register_company(
    req: CompanyRegistrationRequest,
    request: Request,
    diagnostics: bool = Header(default=False, alias="X-Company-Creation-Diagnostics"),
    credentials: Optional[HTTPBasicCredentials] = Depends(optional_basic_auth),
    session: Session = Depends(get_session)
):
    """
    Submit a new company registration.
    Company is created with is_active=False and registration_status='pending'.
    An admin user is created but cannot log in until the company is approved.
    """
    try:
        cid = req.company_id.strip().upper()
        if not cid:
            raise HTTPException(status_code=400, detail="Company ID is required")
        if not req.company_name.strip():
            raise HTTPException(status_code=400, detail="Company name is required")
        if len(req.admin_password) < 6:
            raise HTTPException(status_code=400, detail="Password must be at least 6 characters")

        existing = session.exec(select(Company).where(Company.company_id == cid)).first()
        if existing:
            raise HTTPException(status_code=409, detail=f"Company '{cid}' already exists")

        # Create company — inactive and pending review
        category = req.business_category.strip() if req.business_category else None
        company = Company(
            company_id=cid,
            name=req.company_name.strip(),
            company_email=req.company_email.strip() if req.company_email else None,
            company_phone=req.company_phone.strip() if req.company_phone else None,
            company_address=req.company_address.strip() if req.company_address else None,
            business_category=category,
            is_active=False,
            registration_status="pending",
        )
        session.add(company)
        session.flush()

        # Create admin user (locked out until company is approved)
        admin_user = User(
            company_id=cid,
            username=req.admin_username.strip(),
            password_hash=hash_password(req.admin_password),
            first_name=req.admin_first_name.strip() or "Admin",
            last_name=req.admin_last_name.strip() or "User",
            email=req.admin_email.strip() if req.admin_email else None,
            role=UserRole.ADMIN,
        )
        session.add(admin_user)
        session.flush()
        seed_company_scaffold(session.connection(), cid, str(admin_user.id), category)
        session.commit()

        recipients = []
        for address in [req.company_email, req.admin_email]:
            cleaned = (address or "").strip()
            if cleaned and cleaned not in recipients:
                recipients.append(cleaned)

        email_sent = send_pending_registration_email(
            company_name=req.company_name.strip(),
            company_id=cid,
            recipients=recipients,
        )

        return CompanyRegistrationResponse(
            ok=True,
            company_id=cid,
            company_name=req.company_name.strip(),
            admin_username=req.admin_username.strip(),
            business_category=company.business_category,
            message=(
                "Registration submitted. Your company is pending review. A confirmation email has been sent."
                if email_sent
                else "Registration submitted. Your company is pending review."
            ),
        )

    except HTTPException as exc:
        session.rollback()
        record_user_error(
            session,
            company_id=req.company_id.strip().upper() if req.company_id else None,
            operation="company_registration",
            request_id=_request_id(request),
            status_code=exc.status_code,
        )
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.detail,
            headers={**(exc.headers or {}), **_error_headers(request)},
        )
    except Exception as exc:
        session.rollback()
        logger.exception("Company registration failed")
        info = record_user_error(
            session,
            company_id=req.company_id.strip().upper() if req.company_id else None,
            operation="company_registration",
            request_id=_request_id(request),
            status_code=500,
            technical_detail=technical_error_detail(exc),
        )
        raise HTTPException(
            status_code=500,
            detail=(
                {"message": info.message, "technical_detail": technical_error_detail(exc), "request_id": _request_id(request)}
                if diagnostics and _is_company_creation_admin(credentials)
                else info.message
            ),
            headers=_error_headers(request),
        )


@router.get("/status", response_model=DatabaseStatus)
def get_database_status(session: Session = Depends(get_session)):
    try:
        session.exec(select(Company).limit(1)).first()
        return DatabaseStatus(ok=True, connected=True, message="Database connected")
    except Exception:
        logger.exception("Company registration database health check failed")
        return DatabaseStatus(ok=False, connected=False, message="Database connectivity is temporarily unavailable.")


@router.get("/companies", response_model=List[CompanyInfo])
def list_companies(
    request: Request,
    _: str = Depends(require_company_creation_auth),
    session: Session = Depends(get_session),
):
    """List all companies with registration status (for the management UI)."""
    try:
        companies = session.exec(select(Company).order_by(Company.created_at)).all()
        result = []
        for company in companies:
            users = session.exec(
                select(User).where(User.company_id == company.company_id)
            ).all()
            client_memberships = session.exec(
                select(ClientMembership).where(ClientMembership.company_id == company.company_id)
            ).all()
            result.append(CompanyInfo(
                company_id=company.company_id,
                name=company.name,
                company_email=company.company_email,
                company_phone=company.company_phone,
                company_address=company.company_address,
                business_category=getattr(company, "business_category", None),
                is_active=company.is_active,
                registration_status=getattr(company, "registration_status", "approved"),
                registration_notes=getattr(company, "registration_notes", None),
                access_status=getattr(company, "access_status", "active"),
                disabled_at=getattr(company, "disabled_at", None),
                disabled_by=getattr(company, "disabled_by", None),
                disabled_reason=getattr(company, "disabled_reason", None),
                employee_count=len(users),
                active_subscription_count=sum(1 for item in client_memberships if item.status == "active"),
                pending_subscription_count=sum(1 for item in client_memberships if item.status == "pending_review"),
                subscription_plan=getattr(company, "subscription_plan", "none") or "none",
                subscription_features=_subscription_features(company),
                client_portal_enabled=bool(getattr(company, "client_portal_enabled", False)),
            ))
        return result
    except Exception as exc:
        logger.exception("Failed to list companies")
        info = record_user_error(
            session,
            company_id=None,
            operation="list_companies",
            request_id=_request_id(request),
            status_code=500,
            technical_detail=technical_error_detail(exc),
        )
        raise HTTPException(
            status_code=500,
            detail={"message": info.message, "technical_detail": technical_error_detail(exc), "request_id": _request_id(request)},
            headers=_error_headers(request),
        )


@router.patch("/companies/{company_id}")
def update_company(
    company_id: str,
    body: CompanyUpdate,
    _: str = Depends(require_company_creation_auth),
    session: Session = Depends(get_session),
):
    """Update editable company profile and administrative fields."""
    cid = company_id.strip().upper()
    company = session.exec(select(Company).where(Company.company_id == cid)).first()
    if not company:
        raise HTTPException(status_code=404, detail=f"Company '{cid}' not found")

    updates = body.model_dump(exclude_unset=True)
    if "name" in updates:
        next_name = (updates["name"] or "").strip()
        if not next_name:
            raise HTTPException(status_code=422, detail="Company name cannot be empty.")
        company.name = next_name
    for field in ("company_email", "company_phone", "company_address", "business_category", "timezone", "registration_notes"):
        if field in updates:
            value = updates[field]
            setattr(company, field, value.strip() if isinstance(value, str) else value)

    session.add(company)
    session.commit()
    session.refresh(company)
    return {
        "ok": True,
        "company_id": cid,
        "name": company.name,
        "company_email": company.company_email,
        "company_phone": company.company_phone,
        "company_address": company.company_address,
        "business_category": company.business_category,
        "timezone": company.timezone,
        "registration_notes": company.registration_notes,
        "message": f"Company '{cid}' was updated.",
    }


def _subscription_features(company: Company) -> List[str]:
    try:
        value = json.loads(getattr(company, "subscription_features_json", None) or "[]")
    except (TypeError, ValueError):
        return []
    return [item for item in value if isinstance(item, str) and item in SUBSCRIPTION_FEATURES]


@router.patch("/companies/{company_id}/subscription")
def update_company_subscription(
    company_id: str,
    body: CompanySubscriptionUpdate,
    _: str = Depends(require_company_creation_auth),
    session: Session = Depends(get_session),
):
    """Set company feature entitlements without processing payment."""
    cid = company_id.strip().upper()
    company = session.exec(select(Company).where(Company.company_id == cid)).first()
    if not company:
        raise HTTPException(status_code=404, detail=f"Company '{cid}' not found")

    invalid = sorted(set(body.subscription_features) - SUBSCRIPTION_FEATURES)
    if invalid:
        raise HTTPException(status_code=422, detail=f"Unknown subscription features: {', '.join(invalid)}")

    features = sorted(set(body.subscription_features))
    company.subscription_plan = body.subscription_plan.strip() or "none"
    company.subscription_features_json = json.dumps(features)
    company.client_portal_enabled = body.client_portal_enabled and "client_portal" in features
    session.add(company)
    session.commit()
    return {
        "ok": True,
        "company_id": cid,
        "subscription_plan": company.subscription_plan,
        "subscription_features": features,
        "client_portal_enabled": company.client_portal_enabled,
    }


@router.get("/companies/{company_id}/errors", response_model=List[CompanyErrorInfo])
def get_company_errors(
    company_id: str,
    request: Request,
    _: str = Depends(require_company_creation_auth),
    session: Session = Depends(get_session),
    limit: int = Query(default=50, ge=1, le=200),
):
    """Return sanitized recent errors for the Company Creation management UI."""
    cid = company_id.strip().upper()
    errors = list_company_errors(session, cid, limit)
    return [
        CompanyErrorInfo(
            id=str(error.id),
            company_id=error.company_id,
            request_id=error.request_id,
            operation=error.operation,
            code=error.code,
            severity=error.severity,
            message=error.message,
            technical_detail=error.technical_detail,
            solution_url=error.solution_url,
            created_at=error.created_at.isoformat(),
        )
        for error in errors
    ]


@router.patch("/companies/{company_id}/status")
def update_company_status(
    company_id: str,
    body: CompanyStatusUpdate,
    request: Request,
    _: str = Depends(require_company_creation_auth),
    session: Session = Depends(get_session),
):
    """
    Approve or deny a pending company registration.
    Approving sets is_active=True so the admin can log in.
    """
    if body.status is not None and body.status not in ("approved", "denied"):
        record_user_error(
            session,
            company_id=company_id.strip().upper(),
            operation="update_company_status",
            request_id=_request_id(request),
            status_code=400,
        )
        raise HTTPException(status_code=400, detail="status must be 'approved' or 'denied'")

    company = session.exec(
        select(Company).where(Company.company_id == company_id.upper())
    ).first()

    if not company:
        record_user_error(
            session,
            company_id=company_id.strip().upper(),
            operation="update_company_status",
            request_id=_request_id(request),
            status_code=404,
        )
        raise HTTPException(status_code=404, detail=f"Company '{company_id}' not found")

    try:
        if body.business_category is not None:
            company.business_category = body.business_category.strip() or None

        if body.status is not None:
            company.registration_status = body.status
            company.is_active = body.status == "approved"
        if body.notes is not None:
            company.registration_notes = body.notes

        if body.status == "approved" or (body.business_category is not None and company.is_active):
            admin_user = session.exec(
                select(User)
                .where(User.company_id == company.company_id)
                .where(User.role == UserRole.ADMIN)
                .order_by(User.created_at)
            ).first()
            seed_company_scaffold(
                session.connection(),
                company.company_id,
                str(admin_user.id) if admin_user else None,
                company.business_category,
            )

        session.add(company)
        session.commit()
        session.refresh(company)
    except Exception as exc:
        session.rollback()
        logger.exception("Failed to update company status")
        info = record_user_error(
            session,
            company_id=company.company_id,
            operation="update_company_status",
            request_id=_request_id(request),
            status_code=500,
            technical_detail=technical_error_detail(exc),
        )
        raise HTTPException(
            status_code=500,
            detail={"message": info.message, "technical_detail": technical_error_detail(exc), "request_id": _request_id(request)},
            headers=_error_headers(request),
        )

    status_label = company.registration_status or "updated"
    return {
        "ok": True,
        "company_id": company.company_id,
        "business_category": company.business_category,
        "registration_status": company.registration_status,
        "is_active": company.is_active,
        "message": f"Company '{company.company_id}' has been updated ({status_label}).",
    }


@router.post("/companies/{company_id}/disable")
def disable_company(
    company_id: str,
    body: CompanyAccessUpdate,
    request: Request,
    admin_username: str = Depends(require_company_creation_auth),
    session: Session = Depends(get_session),
):
    """Disable company access without deleting company data."""
    cid = company_id.strip().upper()
    company = session.exec(select(Company).where(Company.company_id == cid)).first()
    if not company:
        raise HTTPException(status_code=404, detail=f"Company '{cid}' not found")

    company.access_status = "disabled"
    company.is_active = False
    company.disabled_at = datetime.utcnow()
    company.disabled_by = admin_username
    company.disabled_reason = (body.reason or "").strip() or None
    session.add(company)
    session.commit()
    session.refresh(company)
    return {
        "ok": True,
        "company_id": cid,
        "access_status": company.access_status,
        "is_active": company.is_active,
        "message": f"Company '{cid}' access has been disabled.",
    }


@router.post("/companies/{company_id}/enable")
def enable_company(
    company_id: str,
    request: Request,
    _: str = Depends(require_company_creation_auth),
    session: Session = Depends(get_session),
):
    """Re-enable an approved company without changing its stored data."""
    cid = company_id.strip().upper()
    company = session.exec(select(Company).where(Company.company_id == cid)).first()
    if not company:
        raise HTTPException(status_code=404, detail=f"Company '{cid}' not found")
    if (company.registration_status or "approved") != "approved":
        raise HTTPException(status_code=409, detail="Only approved companies can be enabled.")

    company.access_status = "active"
    company.is_active = True
    company.disabled_at = None
    company.disabled_by = None
    company.disabled_reason = None
    session.add(company)
    session.commit()
    session.refresh(company)
    return {
        "ok": True,
        "company_id": cid,
        "access_status": company.access_status,
        "is_active": company.is_active,
        "message": f"Company '{cid}' access has been enabled.",
    }


@router.get("/companies/{company_id}/users", response_model=List[CompanyUserInfo])
def list_company_users(
    company_id: str,
    request: Request,
    _: str = Depends(require_company_creation_auth),
    session: Session = Depends(get_session),
):
    """List users for a company (for company creation management UI)."""
    cid = company_id.strip().upper()
    try:
        users = session.exec(
            select(User).where(User.company_id == cid).order_by(User.created_at)
        ).all()
        return [
            CompanyUserInfo(
                id=str(user.id),
                company_id=user.company_id,
                username=user.username,
                email=user.email,
                first_name=user.first_name,
                last_name=user.last_name,
                role=user.role.value if hasattr(user.role, "value") else str(user.role),
                is_active=user.is_active,
                is_locked=user.is_locked,
                force_password_reset=user.force_password_reset,
            )
            for user in users
        ]
    except Exception as exc:
        session.rollback()
        logger.exception("Failed to list company users")
        info = record_user_error(
            session,
            company_id=cid,
            operation="list_company_users",
            request_id=_request_id(request),
            status_code=500,
            technical_detail=technical_error_detail(exc),
        )
        raise HTTPException(
            status_code=500,
            detail={"message": info.message, "technical_detail": technical_error_detail(exc), "request_id": _request_id(request)},
            headers=_error_headers(request),
        )


@router.post("/templates/backfill")
def backfill_company_templates(
    request: Request,
    _: str = Depends(require_company_creation_auth),
    session: Session = Depends(get_session),
):
    """Seed the approved document templates for all existing companies."""
    try:
        seeded_by_company = seed_document_templates_for_all_companies(session.connection())
        session.commit()
        return {
            "ok": True,
            "seeded_companies": seeded_by_company,
            "seeded_count": sum(seeded_by_company.values()) if seeded_by_company else 0,
        }
    except Exception as exc:
        session.rollback()
        logger.exception("Template backfill failed")
        info = record_user_error(
            session,
            company_id=None,
            operation="template_backfill",
            request_id=_request_id(request),
            status_code=500,
            technical_detail=technical_error_detail(exc),
        )
        raise HTTPException(
            status_code=500,
            detail={"message": info.message, "technical_detail": technical_error_detail(exc), "request_id": _request_id(request)},
            headers=_error_headers(request),
        )


@router.patch("/companies/{company_id}/users/{user_id}/credentials", response_model=CompanyUserInfo)
def update_company_user_credentials(
    company_id: str,
    user_id: str,
    body: CompanyUserCredentialsUpdate,
    request: Request,
    _: str = Depends(require_company_creation_auth),
    session: Session = Depends(get_session),
):
    """Update a company user's login credentials and related auth flags."""
    if body.username is None and body.password is None and body.force_password_reset is None:
        raise HTTPException(status_code=400, detail="Provide at least one credential field to update.")

    cid = company_id.strip().upper()
    try:
        user_uuid = UUID(user_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid user id.")

    user = session.exec(
        select(User)
        .where(User.id == user_uuid)
        .where(User.company_id == cid)
    ).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found for this company.")

    if body.username is not None:
        next_username = body.username.strip()
        if not next_username:
            raise HTTPException(status_code=400, detail="Username cannot be empty.")

        duplicate = session.exec(
            select(User)
            .where(User.company_id == cid)
            .where(User.username == next_username)
            .where(User.id != user.id)
        ).first()
        if duplicate:
            raise HTTPException(status_code=409, detail="Username already exists for this company.")

        user.username = next_username

    if body.password is not None:
        if len(body.password) < 6:
            raise HTTPException(status_code=400, detail="Password must be at least 6 characters.")
        user.password_hash = hash_password(body.password)
        user.is_locked = False
        user.failed_login_attempts = 0
        user.locked_until = None
        user.is_active = True

    if body.force_password_reset is not None:
        user.force_password_reset = body.force_password_reset

    try:
        session.add(user)
        session.commit()
        session.refresh(user)
    except HTTPException:
        session.rollback()
        raise
    except Exception as exc:
        session.rollback()
        logger.exception("Failed to update company user credentials")
        info = record_user_error(
            session,
            company_id=cid,
            operation="update_company_user_credentials",
            request_id=_request_id(request),
            status_code=500,
            technical_detail=technical_error_detail(exc),
        )
        raise HTTPException(
            status_code=500,
            detail={"message": info.message, "technical_detail": technical_error_detail(exc), "request_id": _request_id(request)},
            headers=_error_headers(request),
        )

    return CompanyUserInfo(
        id=str(user.id),
        company_id=user.company_id,
        username=user.username,
        email=user.email,
        first_name=user.first_name,
        last_name=user.last_name,
        role=user.role.value if hasattr(user.role, "value") else str(user.role),
        is_active=user.is_active,
        is_locked=user.is_locked,
        force_password_reset=user.force_password_reset,
    )

