"""Pure parsing of successful Stripe sale-payment events."""

from dataclasses import dataclass
from typing import Optional
from uuid import UUID


@dataclass(frozen=True)
class SalePaymentEvent:
    event_type: str
    sale_id: UUID
    checkout_session_id: Optional[str]
    payment_intent_id: Optional[str]
    charge_id: Optional[str]


def parse_sale_payment_event(
    event_type: str,
    payload_obj: dict,
) -> Optional[SalePaymentEvent]:
    metadata = payload_obj.get("metadata", {}) if isinstance(payload_obj, dict) else {}
    sale_id = metadata.get("sale_transaction_id") or payload_obj.get("client_reference_id")
    if not sale_id:
        return None

    try:
        sale_uuid = UUID(str(sale_id))
    except (TypeError, ValueError):
        return None

    if event_type == "checkout.session.completed":
        return SalePaymentEvent(
            event_type=event_type,
            sale_id=sale_uuid,
            checkout_session_id=payload_obj.get("id"),
            payment_intent_id=payload_obj.get("payment_intent"),
            charge_id=None,
        )
    if event_type == "payment_intent.succeeded":
        return SalePaymentEvent(
            event_type=event_type,
            sale_id=sale_uuid,
            checkout_session_id=None,
            payment_intent_id=payload_obj.get("id"),
            charge_id=payload_obj.get("latest_charge"),
        )
    return SalePaymentEvent(
        event_type=event_type,
        sale_id=sale_uuid,
        checkout_session_id=None,
        payment_intent_id=None,
        charge_id=None,
    )
