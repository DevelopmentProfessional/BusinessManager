"""Pure normalization rules for asset-unit creation payloads."""

from typing import Any
from uuid import UUID


ASSET_UNIT_STATES = {"available", "in_use", "maintenance", "arriving_soon"}


class InvalidAssetUnitsPayload(ValueError):
    """Asset-unit input that cannot be accepted for inventory creation."""


def normalize_asset_units_payload(asset_units: Any) -> list[dict[str, Any]]:
    """Validate and normalize optional asset-unit records."""
    if asset_units is None:
        return []
    if not isinstance(asset_units, list):
        raise InvalidAssetUnitsPayload("asset_units must be an array")

    normalized = []
    for index, unit in enumerate(asset_units):
        if not isinstance(unit, dict):
            raise InvalidAssetUnitsPayload(f"asset_units[{index}] must be an object")

        state = str(unit.get("state") or "available").strip().lower()
        if state not in ASSET_UNIT_STATES:
            raise InvalidAssetUnitsPayload(
                f"asset_units[{index}].state must be one of: {sorted(ASSET_UNIT_STATES)}"
            )

        employee_id = unit.get("employee_id")
        if isinstance(employee_id, str):
            employee_id = employee_id.strip() or None
            if employee_id:
                try:
                    employee_id = UUID(employee_id)
                except ValueError as exc:
                    raise InvalidAssetUnitsPayload(
                        f"asset_units[{index}].employee_id must be a valid UUID"
                    ) from exc
        elif employee_id is not None and not isinstance(employee_id, UUID):
            raise InvalidAssetUnitsPayload(f"asset_units[{index}].employee_id must be a valid UUID")

        normalized.append(
            {
                "label": unit.get("label") or None,
                "employee_id": employee_id,
                "state": state,
                "notes": unit.get("notes") or None,
            }
        )

    return normalized
