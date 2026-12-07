import pytest

from domain.inventory_adjustments import (
    InsufficientStockForAdjustment,
    InvalidStockAdjustmentInput,
    UnsupportedInventoryAdjustment,
    calculate_stock_adjustment_quantities,
    validate_stock_adjustment_input,
)


@pytest.mark.parametrize(
    ("raw_delta", "reason", "unit_cost", "message"),
    [
        (True, "count", None, "quantity_delta must be a finite number."),
        (float("inf"), "count", None, "quantity_delta must be a finite number."),
        (0, "count", None, "quantity_delta must not be zero."),
        (1, " ", None, "A reason is required"),
        (1, "count", -0.01, "unit_cost must be a non-negative number."),
    ],
)
def test_invalid_adjustment_input_is_rejected(raw_delta, reason, unit_cost, message):
    with pytest.raises(InvalidStockAdjustmentInput, match=message):
        validate_stock_adjustment_input(raw_delta, reason, unit_cost)


def test_adjustment_input_is_normalized():
    adjustment = validate_stock_adjustment_input("2.5", "  cycle count  ", "4.25")

    assert adjustment.quantity_delta == 2.5
    assert adjustment.reason == "cycle count"
    assert adjustment.unit_cost == 4.25


def test_resource_adjustments_allow_fractional_quantities():
    quantities = calculate_stock_adjustment_quantities("resource", 3, -0.5)

    assert quantities.quantity_before == 3
    assert quantities.quantity_after == 2.5


def test_non_resource_adjustments_accept_whole_integer_quantities():
    quantities = calculate_stock_adjustment_quantities("product", 3, 2)

    assert quantities.quantity_after == 5


@pytest.mark.parametrize("inventory_type", ["product", "service", ""])
def test_non_resource_adjustments_require_whole_quantities(inventory_type):
    with pytest.raises(UnsupportedInventoryAdjustment, match="Only resource stock"):
        calculate_stock_adjustment_quantities(inventory_type, 3, 0.5)


@pytest.mark.parametrize("inventory_type", ["asset", "location"])
def test_assets_and_locations_cannot_be_manually_adjusted(inventory_type):
    with pytest.raises(UnsupportedInventoryAdjustment, match="dedicated workflows"):
        calculate_stock_adjustment_quantities(inventory_type, 3, 1)


def test_adjustment_cannot_reduce_stock_below_zero():
    with pytest.raises(InsufficientStockForAdjustment):
        calculate_stock_adjustment_quantities("product", 2, -3)
