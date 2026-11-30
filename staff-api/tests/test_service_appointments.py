from datetime import datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

from models import Schedule, ServiceAsset, ServiceResource
from service_appointments import consume_schedule_service_resources, reserve_schedule_assets


class Result:
    def __init__(self, value):
        self.value = value

    def all(self):
        return self.value

    def first(self):
        return self.value


class Session:
    def __init__(self, records=None, results=()):
        self.records = records or {}
        self.results = iter(results)
        self.added = []

    def exec(self, _statement):
        return Result(next(self.results))

    def get(self, _model, record_id):
        return self.records.get(record_id)

    def add(self, record):
        self.added.append(record)


def _schedule(service_id, status="scheduled", at=None, schedule_id=None):
    return Schedule(
        id=schedule_id or uuid4(),
        service_id=service_id,
        employee_id=uuid4(),
        appointment_date=at or datetime(2026, 11, 30, 12),
        duration_minutes=60,
        status=status,
        company_id="company-1",
    )


def test_service_completion_consumes_fractional_resources_and_reports_low_stock(monkeypatch):
    service_id, inventory_id = uuid4(), uuid4()
    schedule = _schedule(service_id, status="completed")
    inventory = SimpleNamespace(
        id=inventory_id,
        company_id="company-1",
        name="Massage oil",
        quantity=3,
        min_stock_level=2,
    )
    resource = ServiceResource(
        service_id=service_id,
        inventory_id=inventory_id,
        quantity=2,
        consumption_rate_pct=50,
        company_id="company-1",
    )
    session = Session(records={inventory_id: inventory}, results=(None, None, [resource]))
    consumed = []

    def consume(_session, item, quantity, reference_type, reference_id, company_id):
        consumed.append((item.id, quantity, reference_type, reference_id, company_id))
        item.quantity -= quantity

    monkeypatch.setattr("service_appointments.consume_inventory_fifo", consume)

    warnings = consume_schedule_service_resources(session, schedule, "company-1")

    assert consumed == [(inventory_id, 1, "service_schedule", schedule.id, "company-1")]
    assert warnings == [{
        "inventory_id": str(inventory_id),
        "name": "Massage oil",
        "quantity": 2,
        "min_stock_level": 2,
    }]


def test_service_completion_skips_already_consumed_schedule():
    schedule = _schedule(uuid4(), status="completed")
    session = Session(results=(uuid4(),))

    assert consume_schedule_service_resources(session, schedule, "company-1") == []


def test_service_completion_skips_resources_already_consumed_by_checkout():
    schedule = _schedule(uuid4(), status="completed")
    sale = SimpleNamespace(inventory_consumed_at=datetime(2026, 11, 30, 12))
    session = Session(results=(None, sale))

    assert consume_schedule_service_resources(session, schedule, "company-1") == []


def test_schedule_reserves_available_physical_asset_unit():
    service_id, inventory_id = uuid4(), uuid4()
    schedule = _schedule(service_id)
    requirement = ServiceAsset(
        service_id=service_id,
        inventory_id=inventory_id,
        company_id="company-1",
    )
    unit = SimpleNamespace(
        id=uuid4(),
        inventory_id=inventory_id,
        schedule_id=None,
        state="available",
        created_at=datetime(2026, 1, 1),
    )
    session = Session(results=([requirement], [], [unit], [requirement], []))

    reserve_schedule_assets(session, schedule, "company-1")

    assert unit.schedule_id == schedule.id
    assert unit.state == "in_use"


def test_schedule_rejects_asset_unit_already_reserved_for_overlapping_appointment():
    service_id, inventory_id = uuid4(), uuid4()
    schedule = _schedule(service_id)
    other_schedule = _schedule(service_id, schedule_id=uuid4())
    requirement = ServiceAsset(
        service_id=service_id,
        inventory_id=inventory_id,
        company_id="company-1",
    )
    unit = SimpleNamespace(
        id=uuid4(),
        inventory_id=inventory_id,
        schedule_id=other_schedule.id,
        state="in_use",
        created_at=datetime(2026, 1, 1),
    )
    session = Session(results=([requirement], [other_schedule], [unit], [requirement]))

    with pytest.raises(HTTPException) as exc_info:
        reserve_schedule_assets(session, schedule, "company-1")

    assert exc_info.value.status_code == 409
