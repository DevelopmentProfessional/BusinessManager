"""
AUTH ROUTER  — /api/client/auth
================================
POST   /auth/register  — Create a new client account
POST   /auth/login     — Authenticate, receive JWT
GET    /auth/me        — Return current client profile
PATCH  /auth/me        — Update name / phone / address

Rate limits:
  register: 5 / minute per IP
  login:   10 / minute per IP
  me:      60 / minute per IP
"""

from datetime import datetime, timezone, timedelta
import secrets
import os
import logging
import hashlib
import hmac
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import EmailStr
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlmodel import SQLModel, Session, select
from slowapi import Limiter
from slowapi.util import get_remote_address

import auth as auth_utils
from database import get_session
from email_delivery import EmailDeliveryError, send_email
from models import (
    AppSettings,
    Client,
    Company,
    ClientLogin,
    ClientPublicRead,
    ClientRegister,
    ClientTokenResponse,
    ClientUpdate,
    PasswordResetRequest,
    PasswordResetRequestResponse,
    PasswordResetConfirm,
)

router = APIRouter(prefix="/auth", tags=["auth"])
limiter = Limiter(key_func=get_remote_address)
RESET_TOKEN_EXPIRY_MINUTES = int(os.getenv("CLIENT_RESET_TOKEN_EXPIRY_MINUTES", "30"))
CLAIM_CODE_TTL = timedelta(minutes=10)
CLAIM_CODE_RESEND_DELAY = timedelta(seconds=60)
MAX_CLAIM_CODE_ATTEMPTS = 5
# Token echo is intended only for local development. Production deployments must
# deliver reset tokens through a verified out-of-band channel.
EXPOSE_RESET_TOKEN = (
    os.getenv("CLIENT_EXPOSE_RESET_TOKEN", "false").lower() == "true"
    and os.getenv("ENVIRONMENT", "production").lower() not in {"production", "prod"}
)
logger = logging.getLogger(__name__)


class AccountClaimRequest(SQLModel):
    email: EmailStr
    company_id: str


class AccountClaimConfirm(AccountClaimRequest):
    code: str
    new_password: str


def _normalized_email(email: str) -> str:
    return email.strip().lower()


def _clear_claim_challenge(client: Client) -> None:
    client.email_verification_code_hash = None
    client.email_verification_expires_at = None
    client.email_verification_sent_at = None
    client.email_verification_attempts = 0


@router.post(
    "/register",
    response_model=ClientTokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new client account",
)
@limiter.limit("5/minute")
def register(
    request: Request,
    body: ClientRegister,
    session: Session = Depends(get_session),
):
    """
    Create a new client account.

    Request:
    ```json
    {
      "name": "Jane Smith",
      "email": "jane@example.com",
      "password": "SecurePass123!",
      "phone": "555-1234",
      "company_id": "acme-corp"
    }
    ```
    Response: JWT token + profile summary.
    Error 409 — email already registered for this company.
    """
    normalized_email = _normalized_email(body.email)
    existing = session.exec(
        select(Client).where(
            func.lower(func.trim(Client.email)) == normalized_email,
            Client.company_id == body.company_id,
        )
    ).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    client = Client(
        name=body.name,
        email=normalized_email,
        phone=body.phone,
        password_hash=auth_utils.hash_password(body.password),
        email_verified=False,
        company_id=body.company_id,
    )
    session.add(client)
    try:
        session.commit()
        session.refresh(client)
    except IntegrityError:
        session.rollback()
        duplicate_email = session.exec(
            select(Client).where(
                func.lower(func.trim(Client.email)) == normalized_email,
                Client.company_id == body.company_id,
            )
        ).first()
        if duplicate_email:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists.",
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A client record with these details already exists.",
        )
    except Exception:
        email_hash = hashlib.sha256((body.email or "").strip().lower().encode("utf-8")).hexdigest()[:12]
        logger.exception("Failed to register client for company %s (email_hash=%s)", body.company_id, email_hash)
        session.rollback()
        raise HTTPException(status_code=500, detail="Failed to create account.")

    token = auth_utils.create_access_token(
        client_id=str(client.id),
        email=client.email,
        company_id=client.company_id,
    )
    return ClientTokenResponse(
        access_token=token,
        client_id=str(client.id),
        name=client.name,
        email=client.email,
        membership_tier=client.membership_tier,
    )


@router.post(
    "/claim-account",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Send a verification code to claim a staff-created client record",
)
@limiter.limit("5/minute")
def request_account_claim(
    request: Request,
    body: AccountClaimRequest,
    session: Session = Depends(get_session),
):
    email = _normalized_email(body.email)
    if not email or len(email) > 254 or "@" not in email:
        raise HTTPException(status_code=400, detail="Enter a valid email address.")

    clients = session.exec(
        select(Client)
        .where(
            func.lower(func.trim(Client.email)) == email,
            Client.company_id == body.company_id,
        )
        .with_for_update()
    ).all()
    if not clients:
        raise HTTPException(status_code=404, detail="No claimable client record was found for this email.")
    if len(clients) != 1:
        raise HTTPException(
            status_code=409,
            detail="This email matches multiple client records. Contact the business to resolve the duplicate.",
        )

    client = clients[0]
    if client.password_hash:
        raise HTTPException(status_code=409, detail="This client record already has a portal account. Sign in or reset its password.")

    now = datetime.now(timezone.utc)
    sent_at = client.email_verification_sent_at
    if sent_at and sent_at.replace(tzinfo=timezone.utc) > now - CLAIM_CODE_RESEND_DELAY:
        raise HTTPException(status_code=429, detail="Wait one minute before requesting another verification code.")

    code = f"{secrets.randbelow(100_000_000):08d}"
    client.email_verification_code_hash = hashlib.sha256(code.encode("ascii")).hexdigest()
    client.email_verification_expires_at = now + CLAIM_CODE_TTL
    client.email_verification_sent_at = now
    client.email_verification_attempts = 0

    settings = session.exec(
        select(AppSettings).where(AppSettings.company_id == body.company_id)
    ).first()
    company_name = (getattr(settings, "company_name", None) or "your business").strip()
    try:
        send_email(
            recipient=email,
            subject=f"Verify your {company_name} client portal account",
            text_body=(
                f"Your {company_name} verification code is {code}.\n\n"
                "Enter this code in the client portal within 10 minutes to claim your account. "
                "If you did not request this, you can ignore this message."
            ),
        )
        session.add(client)
        session.commit()
    except EmailDeliveryError as exc:
        logger.warning("Client account claim email delivery failed for company %s", body.company_id)
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not send the verification email. Please try again later.",
        ) from exc
    except Exception:
        session.rollback()
        logger.exception("Failed to prepare client account claim for company %s", body.company_id)
        raise HTTPException(status_code=500, detail="Could not prepare account verification.")

    return {
        "message": "Verification code sent. Enter the code and choose a password to claim your account.",
        "expires_in_minutes": int(CLAIM_CODE_TTL.total_seconds() // 60),
    }


@router.post(
    "/claim-account/verify",
    response_model=ClientTokenResponse,
    summary="Verify email and set a password for a staff-created client record",
)
@limiter.limit("10/minute")
def confirm_account_claim(
    request: Request,
    body: AccountClaimConfirm,
    session: Session = Depends(get_session),
):
    email = _normalized_email(body.email)
    client = session.exec(
        select(Client)
        .where(
            func.lower(func.trim(Client.email)) == email,
            Client.company_id == body.company_id,
        )
        .with_for_update()
    ).first()
    if not client or client.password_hash:
        raise HTTPException(status_code=400, detail="Invalid or expired account verification request.")

    now = datetime.now(timezone.utc)
    expires_at = client.email_verification_expires_at
    if not client.email_verification_code_hash or not expires_at or expires_at.replace(tzinfo=timezone.utc) < now:
        _clear_claim_challenge(client)
        session.add(client)
        session.commit()
        raise HTTPException(status_code=400, detail="The verification code expired. Request a new code.")
    if client.email_verification_attempts >= MAX_CLAIM_CODE_ATTEMPTS:
        raise HTTPException(status_code=429, detail="Too many incorrect codes. Request a new verification code.")

    submitted_hash = hashlib.sha256(body.code.encode("utf-8")).hexdigest()
    if len(body.code) != 8 or not hmac.compare_digest(client.email_verification_code_hash, submitted_hash):
        client.email_verification_attempts += 1
        session.add(client)
        session.commit()
        raise HTTPException(status_code=400, detail="That verification code is not correct.")

    client.email = email
    client.password_hash = auth_utils.hash_password(body.new_password)
    client.email_verified = True
    client.last_login = now.replace(tzinfo=None)
    _clear_claim_challenge(client)
    try:
        session.add(client)
        session.commit()
        session.refresh(client)
    except Exception:
        session.rollback()
        logger.exception("Failed to complete client account claim for company %s", body.company_id)
        raise HTTPException(status_code=500, detail="Failed to finish account setup.")

    token = auth_utils.create_access_token(
        client_id=str(client.id),
        email=client.email,
        company_id=client.company_id,
    )
    return ClientTokenResponse(
        access_token=token,
        client_id=str(client.id),
        name=client.name,
        email=client.email,
        membership_tier=client.membership_tier,
    )


@router.post("/login", response_model=ClientTokenResponse, summary="Authenticate client")
@limiter.limit("10/minute")
def login(
    request: Request,
    body: ClientLogin,
    session: Session = Depends(get_session),
):
    """
    Authenticate with email + password.

    Request:
    ```json
    { "email": "jane@example.com", "password": "SecurePass123!", "company_id": "acme-corp" }
    ```
    Response: JWT Bearer token (24-hour expiry).
    """
    if not body.email:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email is required.")

    if not body.company_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Company ID is required.")

    client = session.exec(
        select(Client).where(
            Client.email == body.email,
            Client.company_id == body.company_id,
        )
    ).first()

    company = session.exec(
        select(Company).where(Company.company_id == body.company_id)
    ).first()
    if not company or not company.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Company access is unavailable.",
        )

    if not client:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email, company, or password.",
        )

    if not client.password_hash:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email, company, or password.",
        )

    if not auth_utils.verify_password(body.password, client.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email, company, or password.")

    client.last_login = datetime.now(timezone.utc)
    try:
        session.commit()
    except Exception:
        session.rollback()

    token = auth_utils.create_access_token(
        client_id=str(client.id),
        email=client.email,
        company_id=client.company_id,
    )
    return ClientTokenResponse(
        access_token=token,
        client_id=str(client.id),
        name=client.name,
        email=client.email,
        membership_tier=client.membership_tier,
    )


@router.get("/me", response_model=ClientPublicRead, summary="Get my profile")
@limiter.limit("60/minute")
def me(
    request: Request,
    current_client: Client = Depends(auth_utils.get_current_client),
):
    return ClientPublicRead(
        id=current_client.id,
        name=current_client.name,
        email=current_client.email,
        phone=current_client.phone,
        address=current_client.address,
        membership_tier=current_client.membership_tier,
        membership_points=current_client.membership_points,
        membership_since=current_client.membership_since,
        membership_expires=current_client.membership_expires,
        company_id=current_client.company_id,
        created_at=current_client.created_at,
    )


@router.patch("/me", response_model=ClientPublicRead, summary="Update my profile")
@limiter.limit("20/minute")
def update_me(
    request: Request,
    body: ClientUpdate,
    current_client: Client = Depends(auth_utils.get_current_client),
    session: Session = Depends(get_session),
):
    """
    Update name, phone, or address. Email and company_id are immutable.

    Request body (all optional):
    ```json
    { "name": "Jane Doe", "phone": "555-9999", "address": "123 Main St" }
    ```
    """
    client = session.get(Client, current_client.id)
    if not client:
        raise HTTPException(status_code=404, detail="Client not found.")

    if body.name is not None:
        client.name = body.name
    if body.phone is not None:
        client.phone = body.phone
    if body.address is not None:
        client.address = body.address

    try:
        session.commit()
        session.refresh(client)
    except Exception:
        session.rollback()
        raise HTTPException(status_code=500, detail="Update failed.")

    return ClientPublicRead(
        id=client.id,
        name=client.name,
        email=client.email,
        phone=client.phone,
        address=client.address,
        membership_tier=client.membership_tier,
        membership_points=client.membership_points,
        membership_since=client.membership_since,
        membership_expires=client.membership_expires,
        company_id=client.company_id,
        created_at=client.created_at,
    )


@router.post(
    "/request-password-reset",
    response_model=PasswordResetRequestResponse,
    summary="Request a client password reset token",
)
@limiter.limit("5/minute")
def request_password_reset(
    request: Request,
    body: PasswordResetRequest,
    session: Session = Depends(get_session),
):
    client = session.exec(
        select(Client).where(
            Client.email == body.email,
            Client.company_id == body.company_id,
        )
    ).first()

    if not client:
        return PasswordResetRequestResponse(
            message="If this account exists, a reset token has been generated.",
        )

    token = secrets.token_urlsafe(24)
    client.reset_token = hashlib.sha256(token.encode("utf-8")).hexdigest()
    client.reset_token_expires = datetime.now(timezone.utc) + timedelta(minutes=RESET_TOKEN_EXPIRY_MINUTES)

    try:
        session.commit()
    except Exception:
        session.rollback()
        raise HTTPException(status_code=500, detail="Failed to prepare password reset.")

    return PasswordResetRequestResponse(
        message="If this account exists, a reset token has been generated.",
        reset_token=token if EXPOSE_RESET_TOKEN else None,
        expires_in_minutes=RESET_TOKEN_EXPIRY_MINUTES,
    )


@router.post("/reset-password", summary="Reset client password with token")
@limiter.limit("10/minute")
def reset_password(
    request: Request,
    body: PasswordResetConfirm,
    session: Session = Depends(get_session),
):
    client = session.exec(
        select(Client).where(
            Client.email == body.email,
            Client.company_id == body.company_id,
        )
    ).first()
    if not client:
        raise HTTPException(status_code=400, detail="Invalid reset request.")

    submitted_token_hash = hashlib.sha256(body.reset_token.encode("utf-8")).hexdigest()
    if not client.reset_token or not hmac.compare_digest(client.reset_token, submitted_token_hash):
        raise HTTPException(status_code=400, detail="Invalid or expired reset token.")

    now = datetime.now(timezone.utc)
    expires_at = client.reset_token_expires
    if not expires_at or expires_at.replace(tzinfo=timezone.utc) < now:
        raise HTTPException(status_code=400, detail="Invalid or expired reset token.")

    client.password_hash = auth_utils.hash_password(body.new_password)
    client.reset_token = None
    client.reset_token_expires = None

    try:
        session.commit()
    except Exception:
        session.rollback()
        raise HTTPException(status_code=500, detail="Failed to reset password.")

    return {"message": "Password reset successful. You can now sign in."}
