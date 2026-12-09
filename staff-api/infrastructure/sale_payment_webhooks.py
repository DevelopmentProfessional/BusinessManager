"""SQLModel adapter for Stripe sale-payment webhook side effects."""

from typing import Callable
from uuid import UUID

from sqlmodel import Session

from application.sale_payment_webhooks import SalePaymentRecord
from models import SaleTransaction, Schedule


class SqlModelSalePaymentWebhookRepository:
    def __init__(
        self,
        session: Session,
        receipt_sender: Callable[[SalePaymentRecord], bool],
        inventory_consumer: Callable[[UUID], object],
    ):
        self._session = session
        self._receipt_sender = receipt_sender
        self._inventory_consumer = inventory_consumer

    def sale(self, sale_id: UUID) -> SaleTransaction | None:
        return self._session.get(SaleTransaction, sale_id)

    def mark_schedule_paid(self, sale: SalePaymentRecord) -> None:
        schedule = self._session.get(Schedule, sale.schedule_id)
        if schedule is not None:
            schedule.is_paid = True
            schedule.sale_transaction_id = sale.id

    def send_receipt(self, sale: SalePaymentRecord) -> bool:
        return self._receipt_sender(sale)

    def consume_inventory(self, sale_id: UUID) -> None:
        self._inventory_consumer(sale_id)

    def commit_payment(self, sale: SalePaymentRecord) -> None:
        self._session.add(sale)
        self._session.commit()

    def rollback(self) -> None:
        self._session.rollback()
