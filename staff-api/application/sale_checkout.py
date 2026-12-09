"""Application workflow for creating Stripe checkout sessions for sales."""

from typing import Any, Mapping, Optional, Protocol

from domain.stripe_payments import (
    StripePaymentSettings,
    resolve_stripe_checkout_base_url,
)


class SaleCheckoutSettingsRepository(Protocol):
    def settings_for_company(self, company_id: Optional[str]) -> StripePaymentSettings:
        """Return the resolved Stripe settings for the sale's company."""


class SaleCheckoutGateway(Protocol):
    def create_session(
        self,
        secret_key: str,
        parameters: Mapping[str, Any],
    ) -> Mapping[str, Any]:
        """Create a provider checkout session."""


def create_sale_checkout_session(
    settings_repository: SaleCheckoutSettingsRepository,
    gateway: SaleCheckoutGateway,
    record: object,
    origin: Optional[str],
    configured_url: str,
) -> tuple[str, Optional[str]]:
    stripe_settings = settings_repository.settings_for_company(getattr(record, "company_id", None))
    if not stripe_settings.enabled or not stripe_settings.secret_key:
        return "", None

    base_url = resolve_stripe_checkout_base_url(origin, configured_url)
    payment_method = str(getattr(record, "payment_method", "") or "").strip().lower()
    if payment_method not in {"card", "card_scan", "tap_pay", "tap_to_pay"}:
        return "", None

    amount = max(0.5, float(getattr(record, "total", 0) or 0))
    sale_id = str(getattr(record, "id", ""))
    company_id = str(getattr(record, "company_id", "") or "")
    session_obj = gateway.create_session(
        stripe_settings.secret_key,
        {
            "mode": "payment",
            "payment_method_types": ["card"],
            "line_items": [
                {
                    "price_data": {
                        "currency": "usd",
                        "product_data": {"name": f"Sale {sale_id[:8] or ''}".strip()},
                        "unit_amount": int(round(amount * 100)),
                    },
                    "quantity": 1,
                }
            ],
            "client_reference_id": sale_id,
            "metadata": {
                "sale_transaction_id": sale_id,
                "company_id": company_id,
            },
            "success_url": (
                f"{base_url}/sales?payment=success&sale_id={sale_id}"
                "&session_id={CHECKOUT_SESSION_ID}"
            ),
            "cancel_url": f"{base_url}/sales?payment=cancelled&sale_id={sale_id}",
        },
    )
    return session_obj.get("url") or "", session_obj.get("id")
