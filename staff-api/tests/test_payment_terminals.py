from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException

from models import CompanyPaymentTerminalConfig, CompanyPaymentTerminalConfigCreate, CompanyPaymentTerminalConfigUpdate
from payment_security import decrypt_details
from routers.payment_terminals import (
    create_payment_terminal_config,
    list_payment_terminal_configs,
    update_payment_terminal_config,
)


class _Result:
    def __init__(self, rows=None, first=None):
        self.rows = rows or []
        self.first_row = first

    def all(self):
        return self.rows

    def first(self):
        return self.first_row


class _TerminalSession:
    def __init__(self, rows=None, first=None):
        self.rows = rows or []
        self.first_row = first
        self.added = []
        self.queries = []

    def exec(self, query):
        self.queries.append(query)
        return _Result(self.rows, self.first_row)

    def add(self, record):
        self.added.append(record)

    def commit(self):
        return None

    def refresh(self, _record):
        return None


def _admin(company_id):
    return SimpleNamespace(role="admin", company_id=company_id)


def _set_encryption_key(monkeypatch):
    monkeypatch.setenv("PAYMENT_DATA_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))


def test_terminal_config_is_company_scoped_encrypted_and_never_returns_credentials(monkeypatch):
    _set_encryption_key(monkeypatch)
    session = _TerminalSession()
    secret = "provider-secret-value"
    payload = CompanyPaymentTerminalConfigCreate(
        provider_id="powertranz",
        device_id="amp_pos",
        label="Front counter",
        environment="test",
        configuration={"merchant_reference": "merchant-1", "client_secret": secret},
    )

    response = create_payment_terminal_config(payload, session, _admin("company-a"))
    stored = session.added[0]

    assert stored.company_id == "company-a"
    assert stored.status == "configuration_only"
    assert secret not in stored.encrypted_config
    assert decrypt_details(stored.encrypted_config)["client_secret"] == secret
    assert response.configured_fields == ["client_secret", "merchant_reference"]
    assert secret not in response.model_dump_json()


def test_terminal_config_rejects_card_data_and_unknown_provider():
    session = _TerminalSession()
    with pytest.raises(HTTPException) as card_error:
        create_payment_terminal_config(
            CompanyPaymentTerminalConfigCreate(
                provider_id="powertranz",
                device_id="amp_pos",
                label="Front counter",
                configuration={"card_number": "4111111111111111"},
            ),
            session,
            _admin("company-a"),
        )
    assert card_error.value.status_code == 422

    with pytest.raises(HTTPException) as provider_error:
        create_payment_terminal_config(
            CompanyPaymentTerminalConfigCreate(
                provider_id="unknown",
                device_id="unknown",
                label="Front counter",
            ),
            session,
            _admin("company-a"),
        )
    assert provider_error.value.status_code == 422
    assert session.added == []


def test_terminal_config_listing_query_is_limited_to_authenticated_company():
    session = _TerminalSession()
    list_payment_terminal_configs(session, _admin("company-a"))

    params = session.queries[0].compile().params
    assert "company-a" in params.values()


def test_terminal_config_updates_keep_saved_secrets_when_input_is_blank(monkeypatch):
    _set_encryption_key(monkeypatch)
    secret = "original-secret"
    from payment_security import encrypt_details

    record = CompanyPaymentTerminalConfig(
        company_id="company-a",
        provider_id="powertranz",
        device_id="amp_pos",
        label="Front counter",
        environment="test",
        encrypted_config=encrypt_details({"client_secret": secret}),
        configured_fields_json='["client_secret"]',
    )
    session = _TerminalSession(first=record)

    response = update_payment_terminal_config(
        record.id,
        CompanyPaymentTerminalConfigUpdate(label="Updated counter", configuration={"client_secret": "  "}),
        session,
        _admin("company-a"),
    )

    assert record.label == "Updated counter"
    assert decrypt_details(record.encrypted_config)["client_secret"] == secret
    assert secret not in response.model_dump_json()
