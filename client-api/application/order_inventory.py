"""Application workflow for deducting inventory from a paid client order."""

from dataclasses import dataclass
from datetime import datetime
from typing import Optional, Protocol
from uuid import UUID

from domain.order_inventory import quantity_after_order_deduction


@dataclass(frozen=True)
class ClientOrderInventoryLine:
    item_type: str
    item_id: Optional[UUID]
    quantity: int


class ClientOrderInventoryRecord(Protocol):
    quantity: float


class ClientOrderRecord(Protocol):
    id: UUID
    company_id: Optional[str]
    inventory_deducted_at: Optional[datetime]


class ClientOrderInventoryRepository(Protocol):
    def order_items(self, order_id: UUID) -> list[ClientOrderInventoryLine]:
        """Load the order's product and service line items."""

    def inventory_record(
        self,
        inventory_id: UUID,
        company_id: Optional[str],
    ) -> Optional[ClientOrderInventoryRecord]:
        """Load an inventory row scoped to its company."""

    def save_inventory_quantity(
        self,
        inventory: ClientOrderInventoryRecord,
        quantity: int,
    ) -> None:
        """Stage a stock update without committing."""

    def mark_inventory_deducted(
        self,
        order: ClientOrderRecord,
        deducted_at: datetime,
    ) -> None:
        """Stage the idempotency marker without committing."""


def deduct_order_inventory(
    repository: ClientOrderInventoryRepository,
    order: ClientOrderRecord,
) -> None:
    """Deduct product lines once, preserving order and transaction ownership."""
    if order.inventory_deducted_at is not None:
        return

    for item in repository.order_items(order.id):
        if item.item_type != "product" or not item.item_id:
            continue
        inventory = repository.inventory_record(item.item_id, order.company_id)
        if inventory is None:
            continue
        new_quantity = quantity_after_order_deduction(inventory.quantity, item.quantity)
        repository.save_inventory_quantity(inventory, new_quantity)

    repository.mark_inventory_deducted(order, datetime.utcnow())
