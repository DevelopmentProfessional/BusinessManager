from types import SimpleNamespace
from uuid import uuid4

from infrastructure.cascade_deletions import SqlModelCascadeDeletionRepository
from models import Inventory, InventoryImage, Schedule, ServiceResource


class FakeResult:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return self.rows


class FakeSession:
    def __init__(self, rows_by_model):
        self.rows_by_model = rows_by_model
        self.deleted = []
        self.added = []

    def exec(self, statement):
        model = statement.column_descriptions[0]["entity"]
        return FakeResult(self.rows_by_model.get(model, []))

    def delete(self, record):
        self.deleted.append(record)

    def add(self, record):
        self.added.append(record)


def test_inventory_cascade_deletes_owned_rows_and_entity_links():
    inventory_id = uuid4()
    image = SimpleNamespace(inventory_id=inventory_id)
    service_link = SimpleNamespace(inventory_id=inventory_id)
    session = FakeSession(
        {
            InventoryImage: [image],
            ServiceResource: [service_link],
        }
    )

    SqlModelCascadeDeletionRepository(session).delete_dependencies("inventory", inventory_id)

    assert session.deleted == [image, service_link]


def test_service_cascade_nullifies_parent_references_without_deleting_records():
    service_id = uuid4()
    schedule = SimpleNamespace(service_id=service_id)
    inventory = SimpleNamespace(service_id=service_id)
    session = FakeSession(
        {
            Schedule: [schedule],
            Inventory: [inventory],
        }
    )

    SqlModelCascadeDeletionRepository(session).delete_dependencies("service", service_id)

    assert schedule.service_id is None
    assert inventory.service_id is None
    assert session.deleted == []
    assert session.added == [schedule, inventory]
