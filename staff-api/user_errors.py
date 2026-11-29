"""Safe user-error classification and persistence helpers."""

import logging
import os
import re
from dataclasses import dataclass
from typing import Optional
from uuid import UUID

from sqlmodel import Session, select

try:
    from backend.models import UserError
except ModuleNotFoundError:
    from models import UserError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class UserErrorInfo:
    code: str
    message: str
    severity: str = "error"
    solution_url: Optional[str] = None


_SENSITIVE_DETAIL_PATTERN = re.compile(
    r"(?i)\b(password|password_hash|secret|token|authorization|database_url|api_key)\b\s*[:=]\s*[^,\s;]+"
)


def technical_error_detail(error: Exception) -> str:
    """Return bounded diagnostics with common credential values redacted."""
    detail = f"{type(error).__name__}: {error}"
    return _SENSITIVE_DETAIL_PATTERN.sub(r"\1=[redacted]", detail)[:2000]


def _support_url() -> Optional[str]:
    value = (os.getenv("SUPPORT_URL") or "").strip()
    return value or None


def classify_user_error(status_code: Optional[int] = None) -> UserErrorInfo:
    if status_code == 400:
        return UserErrorInfo("invalid_request", "Some of the information could not be processed. Review the form and try again.")
    if status_code == 401:
        return UserErrorInfo("authentication_required", "Your sign-in could not be verified. Check your credentials and try again.")
    if status_code == 403:
        return UserErrorInfo("access_denied", "You do not have permission to complete this action.")
    if status_code == 404:
        return UserErrorInfo("not_found", "The requested company or item could not be found.")
    if status_code == 409:
        return UserErrorInfo("conflict", "This request conflicts with information that already exists.")
    return UserErrorInfo(
        "operation_failed",
        "We could not complete this operation. Please try again or contact support.",
        solution_url=_support_url(),
    )


def record_user_error(
    session: Session,
    *,
    company_id: Optional[str],
    operation: str,
    request_id: Optional[str],
    status_code: Optional[int] = None,
    user_id: Optional[UUID] = None,
    technical_detail: Optional[str] = None,
) -> UserErrorInfo:
    info = classify_user_error(status_code)
    try:
        session.add(
            UserError(
                company_id=company_id,
                user_id=user_id,
                request_id=request_id,
                operation=operation,
                code=info.code,
                severity=info.severity,
                message=info.message,
                technical_detail=technical_detail,
                solution_url=info.solution_url,
            )
        )
        session.commit()
    except Exception:
        session.rollback()
        logger.exception("Failed to persist sanitized user error for operation %s", operation)
    return info


def list_company_errors(session: Session, company_id: str, limit: int = 50) -> list[UserError]:
    return list(
        session.exec(
            select(UserError)
            .where(UserError.company_id == company_id)
            .order_by(UserError.created_at.desc())
            .limit(limit)
        ).all()
    )
