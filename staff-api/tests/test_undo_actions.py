from datetime import datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

from application.undo_actions import record_undo_action
from application.undo_execution import UndoAction, UnsupportedUndoTable, undo_last_action
from infrastructure.undo_actions import SqlModelUndoActionRepository
from infrastructure.undo_execution import SqlModelUndoExecutionRepository
from models import Inventory, UserUndoAction


class FakeResult:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return self.rows


class FakeSession:
    def __init__(self, actions=()):
        self.actions = list(actions)
        self.deleted = []
        self.flushed = 0
        self.records = {}

    def add(self, action):
        self.actions.append(action)

    def flush(self):
        self.flushed += 1

    def exec(self, _statement):
        actions = sorted(self.actions, key=lambda action: action.created_at, reverse=True)
        return FakeResult(actions)

    def delete(self, action):
        self.deleted.append(action)

    def get(self, model, record_id):
        return self.records.get((model, record_id))


class FakeUndoRepository:
    def __init__(self):
        self.recorded = []

    def record(self, action, max_actions):
        self.recorded.append((action, max_actions))


class FakeUndoExecutionRepository:
    def __init__(self, action=None, error=None):
        self.action = action
        self.error = error
        self.applied = []
        self.deleted = []
        self.commits = 0
        self.rollbacks = 0

    def latest_action(self, _user_id):
        return self.action

    def restore_feature_bundle(self, _action, _before_state, _company_id):
        raise AssertionError("Unexpected feature-bundle restoration")

    def apply_action(self, action, before_state):
        self.applied.append((action, before_state))
        if self.error:
            raise self.error
        return "Undid update of Inventory"

    def delete_action(self, action):
        self.deleted.append(action)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


def _undo_action():
    return UndoAction(
        id=uuid4(),
        action_type="UPDATE",
        table_name="inventory",
        record_id=str(uuid4()),
        entity_title="Inventory",
        before_state='{"name":"Before"}',
    )


def test_record_undo_action_skips_excluded_tables():
    repository = FakeUndoRepository()

    record_undo_action(
        repository,
        user_id=uuid4(),
        action_type="INSERT",
        table_name="Document_Blob",
        record_id=uuid4(),
    )

    assert repository.recorded == []


def test_record_undo_action_logs_repository_failure(caplog):
    class FailingRepository:
        def record(self, _action, _max_actions):
            raise RuntimeError("database unavailable")

    record_undo_action(
        FailingRepository(),
        user_id=uuid4(),
        action_type="UPDATE",
        table_name="inventory",
        record_id="inventory-1",
    )

    assert "Failed to record undo action for inventory: database unavailable" in caplog.text


def test_sqlmodel_repository_prunes_to_ten_most_recent_actions():
    user_id = uuid4()
    existing_actions = [
        SimpleNamespace(created_at=datetime(2026, 1, 1) + timedelta(minutes=index))
        for index in range(11)
    ]
    session = FakeSession(existing_actions)
    repository = SqlModelUndoActionRepository(session)

    record_undo_action(
        repository,
        user_id=user_id,
        action_type="INSERT",
        table_name="inventory",
        record_id=uuid4(),
        entity_title="Item",
    )

    added_action = next(action for action in session.actions if isinstance(action, UserUndoAction))
    assert added_action.user_id == user_id
    assert added_action.action_type == "INSERT"
    assert added_action.entity_title == "Item"
    assert session.flushed == 1
    assert len(session.deleted) == 2
    assert session.deleted == list(reversed(existing_actions[:2]))


def test_undo_last_action_applies_snapshot_and_consumes_action():
    action = _undo_action()
    repository = FakeUndoExecutionRepository(action)

    result = undo_last_action(repository, action.id, "company-1")

    assert result == {"success": True, "message": "Undid update of Inventory"}
    assert repository.applied == [(action, {"name": "Before"})]
    assert repository.deleted == [action]
    assert repository.commits == 1
    assert repository.rollbacks == 0


def test_undo_last_action_reports_missing_action_without_writes():
    repository = FakeUndoExecutionRepository()

    result = undo_last_action(repository, uuid4(), "company-1")

    assert result == {"success": False, "message": "Can no longer undo"}
    assert repository.commits == 0
    assert repository.rollbacks == 0


def test_undo_last_action_rolls_back_execution_failure():
    action = _undo_action()
    repository = FakeUndoExecutionRepository(action, RuntimeError("database unavailable"))

    result = undo_last_action(repository, action.id, "company-1")

    assert result == {"success": False, "message": "Failed to undo: database unavailable"}
    assert repository.deleted == []
    assert repository.commits == 0
    assert repository.rollbacks == 1


def test_undo_last_action_discards_actions_for_unknown_tables():
    action = _undo_action()
    repository = FakeUndoExecutionRepository(action, UnsupportedUndoTable(action.table_name))

    result = undo_last_action(repository, action.id, "company-1")

    assert result == {"success": False, "message": "Could not undo action for table inventory"}
    assert repository.deleted == [action]
    assert repository.commits == 1


def test_sqlmodel_undo_execution_restores_update_and_delete_snapshots():
    record_id = uuid4()
    supplier_id = uuid4()
    current_record = Inventory(id=record_id, name="Current name", supplier_id=uuid4())
    session = FakeSession()
    session.records[(Inventory, record_id)] = current_record
    repository = SqlModelUndoExecutionRepository(session, lambda _table_name: Inventory)
    update_action = UndoAction(
        id=uuid4(),
        action_type="UPDATE",
        table_name="inventory",
        record_id=str(record_id),
        entity_title="Inventory item",
        before_state=None,
    )

    update_message = repository.apply_action(
        update_action,
        {
            "id": str(uuid4()),
            "created_at": "2026-01-01T00:00:00",
            "name": "Previous name",
            "supplier_id": str(supplier_id),
            "date_of_purchase": "2026-01-02T03:04:05",
        },
    )

    assert update_message == "Undid update of Inventory item"
    assert current_record.id == record_id
    assert current_record.name == "Previous name"
    assert str(current_record.supplier_id) == str(supplier_id)
    assert current_record.date_of_purchase == datetime(2026, 1, 2, 3, 4, 5)
    assert current_record.updated_at is not None

    delete_action = UndoAction(
        id=uuid4(),
        action_type="DELETE",
        table_name="inventory",
        record_id=str(record_id),
        entity_title="Inventory item",
        before_state=None,
    )
    delete_message = repository.apply_action(
        delete_action,
        {"id": str(record_id), "name": "Restored name"},
    )

    assert delete_message == "Undid deletion of Inventory item"
    restored_record = session.actions[-1]
    assert isinstance(restored_record, Inventory)
    assert str(restored_record.id) == str(record_id)
    assert restored_record.name == "Restored name"
