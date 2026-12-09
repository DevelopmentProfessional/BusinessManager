import asyncio
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from models import SaleTransaction, Schedule
from routers import isud


class FakeSession:
    def __init__(self, sale, schedule=None, fail_commit=False):
        self.sale = sale
        self.schedule = schedule
        self.fail_commit = fail_commit
        self.added = []
        self.commit_count = 0
        self.rollback_count = 0

    def get(self, model, record_id):
        if model is SaleTransaction and record_id == self.sale.id:
            return self.sale
        if self.schedule and model is Schedule and record_id == self.schedule.id:
            return self.schedule
        return None

    def add(self, record):
        self.added.append(record)

    def commit(self):
        self.commit_count += 1
        if self.fail_commit:
            raise RuntimeError("database unavailable")

    def rollback(self):
        self.rollback_count += 1


def _request():
    async def receive():
        return {"type": "http.request", "body": b"stripe-payload", "more_body": False}

    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/isud/sale_transaction/webhooks/stripe",
            "headers": [],
            "query_string": b"",
        },
        receive=receive,
    )


def _checkout_event(sale_id):
    return {
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_test_1",
                "payment_intent": "pi_test_1",
                "metadata": {"sale_transaction_id": str(sale_id)},
            }
        },
    }


def test_sale_webhook_marks_payment_and_reconciles_schedule_and_inventory(monkeypatch):
    sale = SimpleNamespace(
        id=uuid4(),
        company_id="company-a",
        paid_at=None,
        stripe_checkout_session_id=None,
        stripe_payment_intent_id=None,
        stripe_charge_id=None,
        schedule_id=uuid4(),
        receipt_emailed_at=None,
    )
    schedule = SimpleNamespace(id=sale.schedule_id, is_paid=False, sale_transaction_id=None)
    session = FakeSession(sale, schedule)
    consumed = []
    monkeypatch.setattr(isud, "_construct_stripe_event", lambda *_args: _checkout_event(sale.id))
    monkeypatch.setattr(isud, "_send_sale_receipt_email", lambda *_args: True)
    monkeypatch.setattr(
        isud,
        "_consume_sale_transaction_inventory",
        lambda actual_session, sale_id: consumed.append((actual_session, sale_id)),
    )

    result = asyncio.run(
        isud.sale_transaction_stripe_webhook(
            _request(),
            stripe_signature="signature",
            session=session,
        )
    )

    assert result == {"received": True}
    assert sale.paid_at is not None
    assert sale.stripe_checkout_session_id == "cs_test_1"
    assert sale.stripe_payment_intent_id == "pi_test_1"
    assert sale.receipt_emailed_at is not None
    assert schedule.is_paid is True
    assert schedule.sale_transaction_id == sale.id
    assert consumed == [(session, sale.id)]
    assert session.commit_count == 1
    assert session.rollback_count == 0


def test_sale_webhook_ignores_invalid_sale_reference(monkeypatch):
    session = FakeSession(SimpleNamespace(id=uuid4()))
    event = _checkout_event("not-a-uuid")
    monkeypatch.setattr(isud, "_construct_stripe_event", lambda *_args: event)

    result = asyncio.run(
        isud.sale_transaction_stripe_webhook(
            _request(),
            stripe_signature="signature",
            session=session,
        )
    )

    assert result == {"received": True}
    assert session.commit_count == 0


def test_sale_webhook_rolls_back_and_returns_http_500_on_persist_failure(monkeypatch):
    sale = SimpleNamespace(
        id=uuid4(),
        company_id="company-a",
        paid_at=None,
        stripe_checkout_session_id=None,
        stripe_payment_intent_id=None,
        stripe_charge_id=None,
        schedule_id=None,
        receipt_emailed_at=None,
    )
    session = FakeSession(sale, fail_commit=True)
    monkeypatch.setattr(isud, "_construct_stripe_event", lambda *_args: _checkout_event(sale.id))
    monkeypatch.setattr(isud, "_send_sale_receipt_email", lambda *_args: False)
    monkeypatch.setattr(isud, "_consume_sale_transaction_inventory", lambda *_args: None)

    with pytest.raises(HTTPException) as error:
        asyncio.run(
            isud.sale_transaction_stripe_webhook(
                _request(),
                stripe_signature="signature",
                session=session,
            )
        )

    assert error.value.status_code == 500
    assert error.value.detail == "Failed to persist sale payment status."
    assert session.rollback_count == 1
