"""Pure validation and quantity rules for manual inventory adjustments."""

import math
from dataclasses import dataclass
from typing import Optional


class InvalidStockAdjustmentInput(ValueError):
    """Input that cannot be accepted for a stock adjustment."""


class UnsupportedInventoryAdjustment(ValueError):
    """An inventory type or quantity is not eligible for manual adjustment."""


class InsufficientStockForAdjustment(ValueError):
    """A stock reduction would result in a negative quantity."""


@dataclass(frozen=True)
class StockAdjustmentInput:
    quantity_delta: float
    reason: str
    unit_cost: Optional[float]


@dataclass(frozen=True)
class StockAdjustmentQuantities:
    quantity_before: float
    quantity_after: float


def validate_stock_adjustment_input(
    raw_delta: object,
    raw_reason: object,
    raw_unit_cost: object,
) -> StockAdjustmentInput:
    try:
        quantity_delta = float(raw_delta)
        if isinstance(raw_delta, bool) or not math.isfinite(quantity_delta):
            raise ValueError
    except (TypeError, ValueError):
        raise InvalidStockAdjustmentInput("quantity_delta must be a finite number.")
    if quantity_delta == 0:
        raise InvalidStockAdjustmentInput("quantity_delta must not be zero.")

    reason = str(raw_reason or "").strip()
    if not reason:
        raise InvalidStockAdjustmentInput("A reason is required for every stock adjustment.")
    if len(reason) > 1000:
        raise InvalidStockAdjustmentInput("Adjustment reason must be 1000 characters or fewer.")

    try:
        unit_cost = float(raw_unit_cost) if raw_unit_cost not in (None, "") else None
    except (TypeError, ValueError):
        raise InvalidStockAdjustmentInput("unit_cost must be a non-negative number.")
    if unit_cost is not None and (not math.isfinite(unit_cost) or unit_cost < 0):
        raise InvalidStockAdjustmentInput("unit_cost must be a non-negative number.")

    return StockAdjustmentInput(quantity_delta, reason, unit_cost)


def calculate_stock_adjustment_quantities(
    inventory_type: Optional[str],
    current_quantity: Optional[float],
    quantity_delta: float,
) -> StockAdjustmentQuantities:
    normalized_type = str(inventory_type or "").lower()
    if normalized_type in {"asset", "location"}:
        raise UnsupportedInventoryAdjustment(
            "Assets and locations are managed through their dedicated workflows."
        )
    if normalized_type != "resource" and not float(quantity_delta).is_integer():
        raise UnsupportedInventoryAdjustment("Only resource stock adjustments may be fractional.")

    quantity_before = max(0.0, float(current_quantity or 0))
    quantity_after = quantity_before + quantity_delta
    if quantity_after < 0:
        raise InsufficientStockForAdjustment("An adjustment cannot reduce stock below zero.")
    return StockAdjustmentQuantities(quantity_before, quantity_after)
