from types import SimpleNamespace

import pytest

from application.schedule_execution import apply_schedule_execution


class FakeRepository:
    def __init__(self, warnings=None):
        self.warnings = warnings or []
        self.calls = []

    def reserve_assets(self, schedule, company_id):
        self.calls.append(("reserve", schedule, company_id))

    def release_assets(self, schedule_id):
        self.calls.append(("release", schedule_id))

    def consume_service_resources(self, schedule, company_id):
        self.calls.append(("consume", schedule, company_id))
        return self.warnings


@pytest.mark.parametrize("status", ["scheduled", "confirmed", "SCHEDULED"])
def test_active_schedules_reserve_assets(status):
    schedule = SimpleNamespace(id="schedule-1", status=status)
    repository = FakeRepository()

    result = apply_schedule_execution(repository, schedule, "company-a")

    assert result == []
    assert repository.calls == [("reserve", schedule, "company-a")]


def test_completed_schedules_release_then_consume_resources():
    schedule = SimpleNamespace(id="schedule-1", status="completed")
    warnings = [{"inventory_id": "item-1", "warning": "low stock"}]
    repository = FakeRepository(warnings)

    result = apply_schedule_execution(repository, schedule, "company-a")

    assert result == warnings
    assert repository.calls == [
        ("release", schedule.id),
        ("consume", schedule, "company-a"),
    ]


def test_other_schedule_states_only_release_assets():
    schedule = SimpleNamespace(id="schedule-1", status="cancelled")
    repository = FakeRepository()

    result = apply_schedule_execution(repository, schedule, "company-a")

    assert result == []
    assert repository.calls == [("release", schedule.id)]
