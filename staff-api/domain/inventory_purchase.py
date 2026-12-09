"""Pure inventory purchase and cost-field normalization rules."""

import math
from datetime import datetime
from typing import Any, MutableMapping


class InvalidInventoryPurchaseDetails(ValueError):
    """Purchase-unit details that cannot be accepted for inventory."""


def normalize_inventory_cost_fields(
    record_data: MutableMapping[str, Any],
    apply_default_purchase_date: bool = False,
) -> None:
    """Normalize cost type aliases and optionally initialize purchase date."""
    raw_cost_type = str(record_data.get("cost_type") or "one_time").strip().lower()
    record_data["cost_type"] = (
        "recurring"
        if raw_cost_type in {"recurring", "rental", "rent", "lease", "monthly"}
        else "one_time"
    )
    if apply_default_purchase_date and not record_data.get("date_of_purchase"):
        record_data["date_of_purchase"] = datetime.utcnow()


def validate_inventory_purchase_details(record_data: MutableMapping[str, Any]) -> None:
    """Normalize and validate purchase-unit fields supplied by generic CRUD."""
    if "purchase_unit" in record_data:
        purchase_unit = str(record_data.get("purchase_unit") or "").strip()
        if not purchase_unit or len(purchase_unit) > 80:
            raise InvalidInventoryPurchaseDetails(
                "Purchase unit is required and must be 80 characters or fewer"
            )
        record_data["purchase_unit"] = purchase_unit

    if "units_per_purchase_unit" not in record_data:
        return
    try:
        units_per_purchase_unit = float(record_data["units_per_purchase_unit"])
    except (TypeError, ValueError) as exc:
        raise InvalidInventoryPurchaseDetails(
            "Units per purchase unit must be a positive whole number"
        ) from exc
    if (
        not math.isfinite(units_per_purchase_unit)
        or units_per_purchase_unit < 1
        or not units_per_purchase_unit.is_integer()
    ):
        raise InvalidInventoryPurchaseDetails(
            "Units per purchase unit must be a positive whole number"
        )
    record_data["units_per_purchase_unit"] = int(units_per_purchase_unit)
