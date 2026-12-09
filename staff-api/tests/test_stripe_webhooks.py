from types import SimpleNamespace

import pytest
from fastapi import HTTPException

import stripe
from routers import isud
from infrastructure.stripe_webhooks import MissingStripeSignature, SqlModelStripeWebhookVerifier


class FakeResult:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return self.rows


class FakeSession:
    def __init__(self, settings_rows=()):
        self.settings_rows = list(settings_rows)
        self.queries = 0

    def exec(self, _statement):
        self.queries += 1
        return FakeResult(self.settings_rows)


def test_missing_signature_fails_before_loading_settings():
    session = FakeSession()
    verifier = SqlModelStripeWebhookVerifier(session)

    with pytest.raises(MissingStripeSignature):
        verifier.construct_event(b"payload", None, None)

    assert session.queries == 0


def test_verifier_tries_company_secrets_in_mode_order_then_environment(monkeypatch):
    rows = [
        SimpleNamespace(
            stripe_mode="live",
            stripe_live_webhook_secret="live-secret",
            stripe_test_webhook_secret="test-secret",
            stripe_webhook_secret="legacy-secret",
        )
    ]
    session = FakeSession(rows)
    verifier = SqlModelStripeWebhookVerifier(session)
    attempts = []
    expected_event = {"type": "checkout.session.completed"}

    def construct_event(_payload, _signature, secret):
        attempts.append(secret)
        if secret == "environment-secret":
            return expected_event
        raise stripe.SignatureVerificationError("invalid signature", "signature")

    monkeypatch.setattr(stripe.Webhook, "construct_event", construct_event)

    event = verifier.construct_event(b"payload", "signature", "environment-secret")

    assert event == expected_event
    assert attempts == [
        "live-secret",
        "legacy-secret",
        "test-secret",
        "environment-secret",
    ]
    assert session.queries == 1


def test_isud_webhook_helper_preserves_http_error_details():
    with pytest.raises(HTTPException) as missing:
        isud._construct_stripe_event(b"payload", None, FakeSession())
    assert missing.value.status_code == 400
    assert missing.value.detail == "Missing Stripe signature header."

    with pytest.raises(HTTPException) as invalid:
        isud._construct_stripe_event(b"payload", "bad-signature", FakeSession())
    assert invalid.value.status_code == 400
    assert invalid.value.detail == "Invalid webhook signature."
