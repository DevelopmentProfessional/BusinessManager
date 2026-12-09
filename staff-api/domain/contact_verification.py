"""Pure email-verification policy for client and supplier contacts."""

from datetime import datetime
from typing import Any, Mapping, MutableMapping, Optional, Protocol


CONTACT_VERIFICATION_FIELDS = (
    "email_verified",
    "email_verification_code_hash",
    "email_verification_expires_at",
    "email_verification_sent_at",
    "email_verification_attempts",
)


class ContactVerificationRecord(Protocol):
    email: Optional[str]
    email_verified: bool
    email_verification_code_hash: Optional[str]
    email_verification_expires_at: Optional[datetime]
    email_verification_sent_at: Optional[datetime]
    email_verification_attempts: int


def strip_untrusted_contact_verification_fields(record_data: MutableMapping[str, Any]) -> None:
    for field in CONTACT_VERIFICATION_FIELDS:
        record_data.pop(field, None)


def invalidate_contact_verification_on_email_change(
    record: ContactVerificationRecord,
    record_data: Mapping[str, Any],
) -> None:
    if "email" not in record_data:
        return
    old_email = (record.email or "").strip().lower()
    new_email = (record_data.get("email") or "").strip().lower()
    if old_email == new_email:
        return
    record.email_verified = False
    record.email_verification_code_hash = None
    record.email_verification_expires_at = None
    record.email_verification_sent_at = None
    record.email_verification_attempts = 0
