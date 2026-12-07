"""Application workflow for estimating inventory demand."""

from datetime import datetime, timedelta
from typing import Iterable, Optional, Protocol
from uuid import UUID

from domain.inventory_replenishment import estimate_daily_usage as apply_usage_policy


class InventoryConsumptionRepository(Protocol):
    def list_demand_consumptions(
        self,
        inventory_id: UUID,
        since: datetime,
    ) -> Iterable[tuple[Optional[datetime], Optional[float]]]:
        """Return demand consumption timestamps and quantities for one inventory item."""


def estimate_daily_usage(
    repository: InventoryConsumptionRepository,
    inventory_id: UUID,
    now: datetime,
) -> Optional[float]:
    """Load an item's demand history and apply the domain replenishment policy."""
    consumptions = repository.list_demand_consumptions(
        inventory_id,
        now - timedelta(days=395),
    )
    return apply_usage_policy(consumptions, now)
