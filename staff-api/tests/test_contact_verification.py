from datetime import datetime
from types import SimpleNamespace

from domain.contact_verification import (
    CONTACT_VERIFICATION_FIELDS,
    invalidate_contact_verification_on_email_change,
    strip_untrusted_contact_verification_fields,
)


def _verified_contact(email="person@example.com"):
    return SimpleNamespace(
        email=email,
        email_verified=True,
        email_verification_code_hash="hashed-code",
        email_verification_expires_at=datetime(2026, 12, 9, 12, 0),
        email_verification_sent_at=datetime(2026, 12, 9, 11, 0),
        email_verification_attempts=2,
    )


def test_strip_untrusted_contact_verification_fields_preserves_other_data():
    record_data = {
        "name": "Contact",
        **{field: "client supplied value" for field in CONTACT_VERIFICATION_FIELDS},
    }

    strip_untrusted_contact_verification_fields(record_data)

    assert record_data == {"name": "Contact"}


def test_email_change_resets_verification_but_case_and_whitespace_changes_do_not():
    record = _verified_contact(" Person@Example.com ")

    invalidate_contact_verification_on_email_change(record, {"email": "person@example.com"})

    assert record.email_verified is True
    assert record.email_verification_code_hash == "hashed-code"

    invalidate_contact_verification_on_email_change(record, {"email": "new@example.com"})

    assert record.email_verified is False
    assert record.email_verification_code_hash is None
    assert record.email_verification_expires_at is None
    assert record.email_verification_sent_at is None
    assert record.email_verification_attempts == 0


def test_missing_email_does_not_reset_verification():
    record = _verified_contact()

    invalidate_contact_verification_on_email_change(record, {"name": "Updated"})

    assert record.email_verified is True
    assert record.email_verification_code_hash == "hashed-code"
    assert record.email_verification_attempts == 2


def test_isud_compatibility_helpers_keep_contact_model_guards():
    from models import Client, Inventory
    from routers import isud

    client_data = {field: "client supplied value" for field in CONTACT_VERIFICATION_FIELDS}
    isud._sanitize_contact_verification_fields(Client, client_data)
    assert client_data == {}

    inventory_data = {field: "unchanged" for field in CONTACT_VERIFICATION_FIELDS}
    isud._sanitize_contact_verification_fields(Inventory, inventory_data)
    assert len(inventory_data) == len(CONTACT_VERIFICATION_FIELDS)

    client = Client(
        name="Contact",
        email="old@example.com",
        email_verified=True,
        email_verification_code_hash="hashed-code",
        email_verification_attempts=1,
    )
    isud._reset_contact_verification_if_email_changed(client, {"email": "new@example.com"})
    assert client.email_verified is False
    assert client.email_verification_code_hash is None
    assert client.email_verification_attempts == 0

    inventory = Inventory(name="Item")
    isud._reset_contact_verification_if_email_changed(inventory, {"email": "new@example.com"})
