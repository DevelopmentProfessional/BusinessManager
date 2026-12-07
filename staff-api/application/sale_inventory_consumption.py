"""Use case for consuming inventory after a sale is finalized."""

import logging
from dataclasses import dataclass
from typing import Optional, Protocol, Sequence
from uuid import UUID

from domain.sale_inventory_consumption import (
    FeatureStockDeduction,
    SaleInventorySnapshot,
    plan_sale_inventory_consumption,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ConsumedInventory:
    inventory_id: UUID
    name: Optional[str]
    quantity: float
    min_stock_level: Optional[float]
    quantity_before: float


class SaleInventoryConsumptionRepository(Protocol):
    def load_sale_snapshot(self, sale_id: UUID) -> Optional[SaleInventorySnapshot]:
        """Return the sale and the persistence facts required to plan consumption."""

    def consume_inventory(
        self,
        inventory_id: UUID,
        quantity: float,
        sale_id: UUID,
        company_id: Optional[str],
    ) -> Optional[ConsumedInventory]:
        """Apply FIFO consumption and return the resulting stock level, if the item exists."""

    def apply_feature_deductions(
        self,
        deductions: Sequence[FeatureStockDeduction],
    ) -> None:
        """Persist inventory feature-option quantity changes."""

    def mark_sale_inventory_consumed(self, sale_id: UUID) -> None:
        """Set the sale's inventory-consumed timestamp without committing the transaction."""


def consume_sale_transaction_inventory(
    repository: SaleInventoryConsumptionRepository,
    sale_id: UUID,
) -> list[dict]:
    """Plan and apply inventory changes while leaving transaction ownership to the caller."""
    snapshot = repository.load_sale_snapshot(sale_id)
    if snapshot is None:
        return []

    plan = plan_sale_inventory_consumption(snapshot)
    for sale_item_id in plan.malformed_mix_item_ids:
        logger.warning("Could not parse mix selections for sale item %s", sale_item_id)

    low_stock_warnings = []
    for inventory_id, quantity in plan.deductions.items():
        consumed = repository.consume_inventory(
            inventory_id,
            quantity,
            snapshot.sale_id,
            snapshot.company_id,
        )
        if (
            consumed is None
            or consumed.min_stock_level is None
            or consumed.quantity > consumed.min_stock_level
        ):
            continue

        warning = {
            "inventory_id": str(consumed.inventory_id),
            "name": consumed.name,
            "quantity": consumed.quantity,
            "min_stock_level": consumed.min_stock_level,
        }
        low_stock_warnings.append(warning)
        logger.warning(
            "Sale inventory consumption left stock below its minimum level",
            extra={
                "company_id": snapshot.company_id,
                "quantity_before": consumed.quantity_before,
                "inventory_id": warning["inventory_id"],
                "inventory_name": warning["name"],
                "quantity": warning["quantity"],
                "min_stock_level": warning["min_stock_level"],
            },
        )

    repository.apply_feature_deductions(plan.feature_deductions)
    repository.mark_sale_inventory_consumed(snapshot.sale_id)
    return low_stock_warnings
