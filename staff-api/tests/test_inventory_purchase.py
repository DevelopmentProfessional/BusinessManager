from datetime import datetime

import pytest
from fastapi import HTTPException

from domain.inventory_purchase import (
    InvalidInventoryPurchaseDetails,
    normalize_inventory_cost_fields,
    validate_inventory_purchase_details,
)


@pytest.mark.parametrize(
    ("raw_cost_type", "expected"),
    [
        (" RENTAL ", "recurring"),
        ("monthly", "recurring"),
        ("one_time", "one_time"),
        ("unexpected", "one_time"),
    ],
)
def test_normalize_inventory_cost_fields(raw_cost_type, expected):
    record_data = {"cost_type": raw_cost_type}

    normalize_inventory_cost_fields(record_data)

    assert record_data["cost_type"] == expected


def test_cost_normalization_defaults_only_missing_or_empty_purchase_date():
    record_data = {"date_of_purchase": None}

    normalize_inventory_cost_fields(record_data, apply_default_purchase_date=True)

    assert isinstance(record_data["date_of_purchase"], datetime)

    existing_date = datetime(2026, 1, 2)
    record_data["date_of_purchase"] = existing_date
    normalize_inventory_cost_fields(record_data, apply_default_purchase_date=True)
    assert record_data["date_of_purchase"] is existing_date


def test_validate_inventory_purchase_details_normalizes_valid_values():
    record_data = {"purchase_unit": " case ", "units_per_purchase_unit": "12.0"}

    validate_inventory_purchase_details(record_data)

    assert record_data == {"purchase_unit": "case", "units_per_purchase_unit": 12}


@pytest.mark.parametrize(
    ("record_data", "message"),
    [
        ({"purchase_unit": " "}, "Purchase unit is required and must be 80 characters or fewer"),
        ({"purchase_unit": "x" * 81}, "Purchase unit is required and must be 80 characters or fewer"),
        ({"units_per_purchase_unit": "1.5"}, "Units per purchase unit must be a positive whole number"),
        ({"units_per_purchase_unit": 0}, "Units per purchase unit must be a positive whole number"),
        ({"units_per_purchase_unit": float("inf")}, "Units per purchase unit must be a positive whole number"),
    ],
)
def test_validate_inventory_purchase_details_rejects_invalid_values(record_data, message):
    with pytest.raises(InvalidInventoryPurchaseDetails, match=message):
        validate_inventory_purchase_details(record_data)


def test_isud_compatibility_helper_maps_domain_validation_to_http_400():
    from routers import isud

    with pytest.raises(HTTPException) as exc_info:
        isud._validate_inventory_purchase_details({"units_per_purchase_unit": "1.5"})

    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "Units per purchase unit must be a positive whole number"
