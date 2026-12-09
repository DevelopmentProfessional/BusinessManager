"""Stripe webhook signature verification adapter."""

from typing import Any, Optional

import stripe
from sqlmodel import Session, select

from domain.stripe_payments import stripe_webhook_secret_candidates
from models import AppSettings


class MissingStripeSignature(Exception):
    """A webhook request did not include its Stripe signature."""


class InvalidStripeWebhookSignature(Exception):
    """No configured Stripe webhook secret validated the request."""


class SqlModelStripeWebhookVerifier:
    def __init__(self, session: Session):
        self._session = session

    def construct_event(
        self,
        payload: bytes,
        signature: Optional[str],
        environment_secret: Optional[str],
    ) -> Any:
        if not signature:
            raise MissingStripeSignature

        settings_rows = self._session.exec(select(AppSettings)).all()
        secrets = stripe_webhook_secret_candidates(settings_rows, environment_secret)
        for secret in secrets:
            try:
                return stripe.Webhook.construct_event(payload, signature, secret)
            except stripe.SignatureVerificationError:
                continue
            except Exception:
                continue

        raise InvalidStripeWebhookSignature
