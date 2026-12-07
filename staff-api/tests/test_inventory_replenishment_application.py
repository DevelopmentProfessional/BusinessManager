from datetime import datetime, timedelta
from uuid import uuid4

import pytest

from application.inventory_replenishment import estimate_daily_usage


class FakeInventoryConsumptionRepository:
    def __init__(self, consumptions):
        self.consumptions = consumptions
        self.inventory_id = None
        self.since = None

    def list_demand_consumptions(self, inventory_id, since):
        self.inventory_id = inventory_id
        self.since = since
        return self.consumptions


def test_usage_workflow_requests_history_and_applies_domain_policy():
    now = datetime(2026, 6, 30)
    inventory_id = uuid4()
    consumptions = [
        (now - timedelta(days=day), 0.5)
        for day in range(1, 31)
    ]
    repository = FakeInventoryConsumptionRepository(consumptions)

    result = estimate_daily_usage(repository, inventory_id, now)

    assert result == pytest.approx(0.35)
    assert repository.inventory_id == inventory_id
    assert repository.since == now - timedelta(days=395)
