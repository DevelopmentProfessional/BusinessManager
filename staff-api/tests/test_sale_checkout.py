from types import SimpleNamespace
from uuid import uuid4

from application.sale_checkout import create_sale_checkout_session
from domain.stripe_payments import StripePaymentSettings


class FakeSettingsRepository:
    def __init__(self, settings):
        self.settings = settings
        self.company_ids = []

    def settings_for_company(self, company_id):
        self.company_ids.append(company_id)
        return self.settings


class FakeCheckoutGateway:
    def __init__(self):
        self.calls = []

    def create_session(self, secret_key, parameters):
        self.calls.append((secret_key, parameters))
        return {"url": "https://checkout.example/session", "id": "cs_test_1"}


def _enabled_settings(secret_key="sk_test"):
    return StripePaymentSettings(
        enabled=True,
        mode="test",
        secret_key=secret_key,
        webhook_secret="whsec_test",
        webhook_secrets=("whsec_test",),
    )


def test_sale_checkout_skips_disabled_settings_and_offline_payments():
    record = SimpleNamespace(company_id="company-a", payment_method="cash", total=5, id=uuid4())
    settings_repository = FakeSettingsRepository(_enabled_settings())
    gateway = FakeCheckoutGateway()

    assert create_sale_checkout_session(
        settings_repository,
        gateway,
        record,
        None,
        "https://app.vadpivi.com",
    ) == ("", None)
    assert gateway.calls == []

    settings_repository = FakeSettingsRepository(_enabled_settings(secret_key=None))
    assert create_sale_checkout_session(
        settings_repository,
        gateway,
        record,
        None,
        "https://app.vadpivi.com",
    ) == ("", None)
    assert gateway.calls == []


def test_sale_checkout_creates_card_session_with_existing_amount_and_url_contract():
    sale_id = uuid4()
    record = SimpleNamespace(
        id=sale_id,
        company_id="company-a",
        payment_method="tap_to_pay",
        total=0.25,
    )
    settings_repository = FakeSettingsRepository(_enabled_settings())
    gateway = FakeCheckoutGateway()

    result = create_sale_checkout_session(
        settings_repository,
        gateway,
        record,
        "https://app.vadpivi.com/",
        "https://configured.example/",
    )

    assert result == ("https://checkout.example/session", "cs_test_1")
    assert settings_repository.company_ids == ["company-a"]
    secret_key, parameters = gateway.calls[0]
    assert secret_key == "sk_test"
    assert parameters["mode"] == "payment"
    assert parameters["payment_method_types"] == ["card"]
    assert parameters["line_items"][0]["price_data"]["unit_amount"] == 50
    assert parameters["client_reference_id"] == str(sale_id)
    assert parameters["metadata"] == {
        "sale_transaction_id": str(sale_id),
        "company_id": "company-a",
    }
    assert parameters["success_url"] == (
        f"https://app.vadpivi.com/sales?payment=success&sale_id={sale_id}"
        "&session_id={CHECKOUT_SESSION_ID}"
    )
    assert parameters["cancel_url"] == (
        f"https://app.vadpivi.com/sales?payment=cancelled&sale_id={sale_id}"
    )
