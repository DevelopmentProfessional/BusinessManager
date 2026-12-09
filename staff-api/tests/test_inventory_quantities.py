import pytest
from fastapi import HTTPException

from domain.inventory_quantities import (
    InvalidInventoryQuantity,
    validate_inventory_creation_quantities,
    validate_inventory_min_stock_level,
)


@pytest.mark.parametrize(
    ("inventory_type", "quantity", "minimum"),
    [
        ("product", 2, 1),
        ("resource", 1.5, 0.5),
        ("asset", 0, None),
    ],
)
def test_creation_quantity_precision_allows_supported_values(inventory_type, quantity, minimum):
    validate_inventory_creation_quantities(inventory_type, quantity, minimum)


@pytest.mark.parametrize(
    ("quantity", "minimum", "message"),
    [
        (1.5, 1, "Only resource stock quantities may be fractional."),
        (1, 0.5, "Only resource stock thresholds may be fractional."),
    ],
)
def test_creation_quantity_precision_rejects_fractional_nonresource_values(quantity, minimum, message):
    with pytest.raises(InvalidInventoryQuantity, match=message):
        validate_inventory_creation_quantities("product", quantity, minimum)


def test_update_threshold_skips_resources_and_missing_values():
    validate_inventory_min_stock_level("resource", 1.5)
    validate_inventory_min_stock_level("product", None)


def test_update_threshold_preserves_fractional_and_invalid_value_errors():
    with pytest.raises(InvalidInventoryQuantity) as fractional:
        validate_inventory_min_stock_level("product", "1.5")
    assert str(fractional.value) == "Only resource stock thresholds may be fractional."

    with pytest.raises(InvalidInventoryQuantity) as invalid:
        validate_inventory_min_stock_level("product", "invalid")
    assert str(invalid.value) == "min_stock_level must be a non-negative number."


def test_isud_compatibility_helpers_map_policy_errors_to_http_400():
    from routers import isud

    with pytest.raises(HTTPException) as exc_info:
        isud._validate_inventory_min_stock_level("product", "invalid")

    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "min_stock_level must be a non-negative number."
