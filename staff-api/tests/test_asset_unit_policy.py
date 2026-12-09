from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from domain.asset_units import (
    ASSET_UNIT_STATES,
    InvalidAssetUnitsPayload,
    normalize_asset_units_payload,
)


def test_normalize_asset_units_handles_missing_payload_and_defaults():
    assert normalize_asset_units_payload(None) == []
    assert normalize_asset_units_payload([]) == []
    assert normalize_asset_units_payload([{}]) == [
        {"label": None, "employee_id": None, "state": "available", "notes": None}
    ]


def test_normalize_asset_units_normalizes_state_and_employee_uuid():
    employee_id = uuid4()

    result = normalize_asset_units_payload(
        [{"label": "Unit 1", "employee_id": f" {employee_id} ", "state": " IN_USE ", "notes": "Assigned"}]
    )

    assert result == [
        {
            "label": "Unit 1",
            "employee_id": UUID(str(employee_id)),
            "state": "in_use",
            "notes": "Assigned",
        }
    ]


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ("not-an-array", "asset_units must be an array"),
        ([None], "asset_units[0] must be an object"),
        (
            [{"state": "unknown"}],
            f"asset_units[0].state must be one of: {sorted(ASSET_UNIT_STATES)}",
        ),
        (
            [{"employee_id": "not-a-uuid"}],
            "asset_units[0].employee_id must be a valid UUID",
        ),
        (
            [{"employee_id": 12}],
            "asset_units[0].employee_id must be a valid UUID",
        ),
    ],
)
def test_normalize_asset_units_rejects_invalid_payloads(payload, message):
    with pytest.raises(InvalidAssetUnitsPayload) as exc_info:
        normalize_asset_units_payload(payload)

    assert str(exc_info.value) == message


def test_isud_compatibility_helper_maps_asset_policy_errors_to_http_400():
    from routers import isud

    with pytest.raises(HTTPException) as exc_info:
        isud._normalize_asset_units_payload([{"employee_id": "not-a-uuid"}])

    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "asset_units[0].employee_id must be a valid UUID"
