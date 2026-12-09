"""SQLModel persistence adapter for asset-unit creation."""

from uuid import UUID

from sqlmodel import Session

from application.asset_units import AssetUnitData, InventoryRecord
from models import AssetUnit, User


class SqlModelAssetUnitRepository:
    def __init__(self, session: Session):
        self._session = session

    def employee_belongs_to_company(self, employee_id: UUID, company_id: str) -> bool:
        employee = self._session.get(User, employee_id)
        return bool(employee and employee.company_id == company_id)

    def create_units(
        self,
        inventory_record: InventoryRecord,
        company_id: str,
        units: list[AssetUnitData],
    ) -> None:
        for unit in units:
            self._session.add(
                AssetUnit(
                    inventory_id=inventory_record.id,
                    label=unit.label,
                    employee_id=unit.employee_id,
                    state=unit.state,
                    notes=unit.notes,
                    company_id=company_id,
                )
            )
        inventory_record.quantity = len(units)
        self._session.add(inventory_record)
