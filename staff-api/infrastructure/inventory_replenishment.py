"""SQLModel persistence adapter for inventory replenishment."""

from datetime import datetime
from typing import Optional
from uuid import UUID

from sqlmodel import Session, select

from models import InventoryCostConsumption


DEMAND_REFERENCE_TYPES = ("sale", "client_order", "production_task", "feature_deduction")


class SqlModelInventoryConsumptionRepository:
    def __init__(self, session: Session):
        self._session = session

    def list_demand_consumptions(
        self,
        inventory_id: UUID,
        since: datetime,
    ) -> list[tuple[Optional[datetime], Optional[float]]]:
        rows = self._session.exec(
            select(InventoryCostConsumption).where(
                InventoryCostConsumption.inventory_id == inventory_id,
                InventoryCostConsumption.reference_type.in_(DEMAND_REFERENCE_TYPES),
                InventoryCostConsumption.created_at >= since,
            )
        ).all()
        return [(row.created_at, row.quantity) for row in rows]
