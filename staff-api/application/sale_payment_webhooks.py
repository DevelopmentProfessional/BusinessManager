"""Application workflow for completing Stripe sale payments."""

from datetime import datetime
from typing import Optional, Protocol
from uuid import UUID

from domain.sale_payment_events import parse_sale_payment_event


class SalePaymentRecord(Protocol):
    id: UUID
    schedule_id: Optional[UUID]
    paid_at: Optional[datetime]
    stripe_checkout_session_id: Optional[str]
    stripe_payment_intent_id: Optional[str]
    stripe_charge_id: Optional[str]
    receipt_emailed_at: Optional[datetime]


class SalePaymentWebhookRepository(Protocol):
    def sale(self, sale_id: UUID) -> Optional[SalePaymentRecord]:
        """Load a sale transaction."""

    def mark_schedule_paid(self, sale: SalePaymentRecord) -> None:
        """Mark the linked schedule as paid, when present."""

    def send_receipt(self, sale: SalePaymentRecord) -> bool:
        """Send the customer receipt, if configured."""

    def consume_inventory(self, sale_id: UUID) -> None:
        """Consume inventory for the paid transaction."""

    def commit_payment(self, sale: SalePaymentRecord) -> None:
        """Commit payment and inventory state."""

    def rollback(self) -> None:
        """Rollback a failed payment/inventory transaction."""


class SalePaymentPersistenceError(Exception):
    """Payment status or its inventory effects could not be persisted."""


def apply_sale_payment_event(
    repository: SalePaymentWebhookRepository,
    event_type: str,
    payload_obj: dict,
) -> bool:
    """Apply a successful payment event; return False for unrelated events."""
    payment_event = parse_sale_payment_event(event_type, payload_obj)
    if payment_event is None:
        return False
    sale = repository.sale(payment_event.sale_id)
    if sale is None:
        return False
    if payment_event.event_type not in {
        "checkout.session.completed",
        "payment_intent.succeeded",
    }:
        return False

    sale.paid_at = sale.paid_at or datetime.utcnow()
    if payment_event.event_type == "checkout.session.completed":
        sale.stripe_checkout_session_id = (
            payment_event.checkout_session_id or sale.stripe_checkout_session_id
        )
        sale.stripe_payment_intent_id = (
            payment_event.payment_intent_id or sale.stripe_payment_intent_id
        )
    else:
        sale.stripe_payment_intent_id = (
            payment_event.payment_intent_id or sale.stripe_payment_intent_id
        )
        sale.stripe_charge_id = payment_event.charge_id or sale.stripe_charge_id

    if sale.schedule_id:
        repository.mark_schedule_paid(sale)
    if not sale.receipt_emailed_at and repository.send_receipt(sale):
        sale.receipt_emailed_at = datetime.utcnow()

    try:
        repository.consume_inventory(sale.id)
        repository.commit_payment(sale)
    except Exception as exc:
        repository.rollback()
        raise SalePaymentPersistenceError from exc
    return True
