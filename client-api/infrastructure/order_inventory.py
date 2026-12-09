"""SQLModel persistence adapter for client-order inventory deduction."""

from typing import Optional
from uuid import UUID

from sqlmodel import Session, select

from application.order_inventory import (
    ClientOrderInventoryLine,
    ClientOrderInventoryRecord,
    ClientOrderRecord,
)
from models import ClientOrderItem, Inventory


class SqlModelClientOrderInventoryRepository:
    def __init__(self, session: Session):
        self._session = session

    def order_items(self, order_id: UUID) -> list[ClientOrderInventoryLine]:
        rows = self._session.exec(
            select(ClientOrderItem).where(ClientOrderItem.order_id == order_id)
        ).all()
        return [
            ClientOrderInventoryLine(
                item_type=row.item_type,
                item_id=row.item_id,
                quantity=row.quantity,
            )
            for row in rows
        ]

    def inventory_record(
        self,
        inventory_id: UUID,
        company_id: Optional[str],
    ) -> Optional[Inventory]:
        return self._session.exec(
            select(Inventory).where(
                Inventory.id == inventory_id,
                Inventory.company_id == company_id,
            )
        ).first()

    def save_inventory_quantity(
        self,
        inventory: ClientOrderInventoryRecord,
        quantity: int,
    ) -> None:
        inventory.quantity = quantity
        self._session.add(inventory)

    def mark_inventory_deducted(
        self,
        order: ClientOrderRecord,
        deducted_at,
    ) -> None:
        order.inventory_deducted_at = deducted_at
        self._session.add(order)
