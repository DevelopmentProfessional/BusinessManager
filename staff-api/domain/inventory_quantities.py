"""Pure stock-threshold rules for generic inventory CRUD."""

from typing import Optional


class InvalidInventoryQuantity(ValueError):
    """A quantity does not satisfy the inventory type's precision rules."""


def validate_inventory_creation_quantities(
    inventory_type: Optional[str],
    quantity: Optional[float],
    min_stock_level: Optional[float],
) -> None:
    if str(inventory_type or "").lower() == "resource":
        return
    if not float(quantity or 0).is_integer():
        raise InvalidInventoryQuantity("Only resource stock quantities may be fractional.")
    if min_stock_level is not None and not float(min_stock_level).is_integer():
        raise InvalidInventoryQuantity("Only resource stock thresholds may be fractional.")


def validate_inventory_min_stock_level(
    inventory_type: Optional[str],
    value: Optional[object],
) -> None:
    if value is None or str(inventory_type or "").lower() == "resource":
        return
    try:
        is_integer = float(value).is_integer()
    except (TypeError, ValueError) as exc:
        raise InvalidInventoryQuantity("min_stock_level must be a non-negative number.") from exc
    if not is_integer:
        raise InvalidInventoryQuantity("Only resource stock thresholds may be fractional.")
