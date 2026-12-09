"""Stripe SDK adapters for sale checkout creation."""

from typing import Optional

import stripe
from sqlmodel import Session, select

from domain.stripe_payments import StripePaymentSettings, resolve_stripe_payment_settings
from models import AppSettings


class SqlModelSaleCheckoutSettingsRepository:
    def __init__(self, session: Session):
        self._session = session

    def settings_for_company(self, company_id: Optional[str]) -> StripePaymentSettings:
        if not company_id:
            return resolve_stripe_payment_settings(None)
        settings = self._session.exec(
            select(AppSettings).where(AppSettings.company_id == company_id)
        ).first()
        return resolve_stripe_payment_settings(settings)


class StripeSaleCheckoutGateway:
    def create_session(self, secret_key: str, parameters: dict):
        stripe.api_key = secret_key
        return stripe.checkout.Session.create(**parameters)
