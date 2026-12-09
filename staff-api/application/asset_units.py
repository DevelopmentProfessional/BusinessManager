"""Application workflow for creating concrete units for asset inventory."""

from dataclasses import dataclass
from typing import Optional, Protocol
from uuid import UUID

from domain.asset_units import normalize_asset_units_payload


@dataclass(frozen=True)
class AssetUnitData:
    label: Optional[str]
    employee_id: Optional[UUID]
    state: str
    notes: Optional[str]


class InventoryRecord(Protocol):
    id: UUID
    quantity: float


class AssetUnitRepository(Protocol):
    def employee_belongs_to_company(self, employee_id: UUID, company_id: str) -> bool:
        """Check that an assigned employee belongs to the inventory company."""

    def create_units(
        self, inventory_record: InventoryRecord, company_id: str, units: list[AssetUnitData]
    ) -> None:
        """Add the units and synchronize the inventory quantity without committing."""


class InvalidAssetUnitAssignment(ValueError):
    """An assigned employee is not valid for the inventory company."""


def create_initial_asset_units(
    repository: AssetUnitRepository,
    inventory_record: InventoryRecord,
    company_id: str,
    provided_units: object,
) -> None:
    """Create the supplied asset units or one default unit when omitted."""
    normalized_units = normalize_asset_units_payload(provided_units)
    if not normalized_units:
        normalized_units = [
            {"label": "Unit 1", "employee_id": None, "state": "available", "notes": None}
        ]

    units = [AssetUnitData(**unit) for unit in normalized_units]
    for unit in units:
        if unit.employee_id and not repository.employee_belongs_to_company(
            unit.employee_id, company_id
        ):
            raise InvalidAssetUnitAssignment("Assigned employee is invalid for this company")
    repository.create_units(inventory_record, company_id, units)
