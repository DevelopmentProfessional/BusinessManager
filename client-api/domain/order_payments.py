"""Payment-method and webhook-binding rules for client orders."""


class InvalidOrderPaymentBinding(ValueError):
    """A payment event does not match its client order."""


def normalize_order_payment_method(value: str | None) -> str:
    normalized = (value or "").strip().lower()
    if normalized in {"", "pending", "payment_pending"}:
        return "card"
    return normalized


def validate_order_payment_binding(
    company_id: str | None,
    total: float | None,
    stripe_payment_intent_id: str | None,
    event_type: str,
    payload_obj: dict,
) -> None:
    metadata = payload_obj.get("metadata") or {}
    if str(metadata.get("company_id") or "") != str(company_id or ""):
        raise InvalidOrderPaymentBinding("Webhook tenant mismatch.")

    expected_cents = int(round(float(total or 0) * 100))
    if event_type == "checkout.session.completed":
        received_cents = payload_obj.get("amount_total")
        payment_intent_id = payload_obj.get("payment_intent")
    else:
        received_cents = payload_obj.get("amount_received")
        payment_intent_id = payload_obj.get("id")

    if received_cents is None or int(received_cents) != expected_cents:
        raise InvalidOrderPaymentBinding("Webhook amount mismatch.")
    if (
        stripe_payment_intent_id
        and payment_intent_id
        and str(stripe_payment_intent_id) != str(payment_intent_id)
    ):
        raise InvalidOrderPaymentBinding("Webhook payment mismatch.")
