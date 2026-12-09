from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

from application.asset_units import AssetUnitData, InvalidAssetUnitAssignment, create_initial_asset_units
from infrastructure.asset_units import SqlModelAssetUnitRepository
from models import AssetUnit, Inventory


class FakeAssetUnitRepository:
    def __init__(self, valid_employees=()):
        self.valid_employees = set(valid_employees)
        self.checked_employees = []
        self.created = []

    def employee_belongs_to_company(self, employee_id, _company_id):
        self.checked_employees.append(employee_id)
        return employee_id in self.valid_employees

    def create_units(self, inventory_record, company_id, units):
        self.created.append((inventory_record, company_id, units))
        inventory_record.quantity = len(units)


class FakeSession:
    def __init__(self, employee):
        self.employee = employee
        self.added = []

    def get(self, _model, _employee_id):
        return self.employee

    def add(self, record):
        self.added.append(record)


def test_asset_unit_use_case_creates_default_unit_when_payload_is_empty():
    inventory = SimpleNamespace(id=uuid4(), quantity=0)
    repository = FakeAssetUnitRepository()

    create_initial_asset_units(repository, inventory, "company-a", None)

    assert repository.created[0][0] is inventory
    assert repository.created[0][1] == "company-a"
    assert repository.created[0][2] == [
        AssetUnitData(label="Unit 1", employee_id=None, state="available", notes=None)
    ]
    assert inventory.quantity == 1


def test_asset_unit_use_case_rejects_employee_from_another_company_before_writes():
    employee_id = uuid4()
    inventory = SimpleNamespace(id=uuid4(), quantity=0)
    repository = FakeAssetUnitRepository()

    with pytest.raises(InvalidAssetUnitAssignment, match="Assigned employee is invalid for this company"):
        create_initial_asset_units(
            repository,
            inventory,
            "company-a",
            [{"employee_id": employee_id}],
        )

    assert repository.checked_employees == [employee_id]
    assert repository.created == []
    assert inventory.quantity == 0


def test_sqlmodel_asset_unit_adapter_validates_company_and_adds_rows_without_commit():
    employee_id = uuid4()
    inventory = Inventory(id=uuid4(), name="Camera", type="asset", quantity=0)
    session = FakeSession(SimpleNamespace(company_id="company-a"))
    repository = SqlModelAssetUnitRepository(session)

    create_initial_asset_units(
        repository,
        inventory,
        "company-a",
        [{"label": "Serial 1", "employee_id": str(employee_id), "state": "in_use"}],
    )

    assert len(session.added) == 2
    asset_unit, updated_inventory = session.added
    assert isinstance(asset_unit, AssetUnit)
    assert asset_unit.inventory_id == inventory.id
    assert asset_unit.label == "Serial 1"
    assert str(asset_unit.employee_id) == str(employee_id)
    assert asset_unit.state == "in_use"
    assert asset_unit.company_id == "company-a"
    assert updated_inventory is inventory
    assert inventory.quantity == 1


def test_isud_asset_unit_creation_preserves_cross_company_http_error():
    from routers import isud

    inventory = Inventory(id=uuid4(), name="Camera", type="asset", quantity=0)
    session = FakeSession(SimpleNamespace(company_id="company-b"))

    with pytest.raises(HTTPException) as exc_info:
        isud._create_initial_asset_units_for_inventory(
            session,
            inventory,
            "company-a",
            [{"employee_id": str(uuid4())}],
        )

    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "Assigned employee is invalid for this company"
    assert session.added == []
    assert inventory.quantity == 0
