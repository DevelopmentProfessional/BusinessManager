"""Application workflow for executing the user's most recent undo action."""

import json
from dataclasses import dataclass
from typing import Optional, Protocol
from uuid import UUID


@dataclass(frozen=True)
class UndoAction:
    id: UUID
    action_type: str
    table_name: str
    record_id: str
    entity_title: Optional[str]
    before_state: Optional[str]


class UnsupportedUndoTable(Exception):
    def __init__(self, table_name: str):
        self.table_name = table_name
        super().__init__(table_name)


class UndoExecutionRepository(Protocol):
    def latest_action(self, user_id: UUID) -> Optional[UndoAction]:
        """Return the user's newest undo action, if one exists."""

    def restore_feature_bundle(
        self,
        action: UndoAction,
        before_state: dict,
        company_id: Optional[str],
    ) -> None:
        """Restore a deleted feature and its dependent rows."""

    def apply_action(self, action: UndoAction, before_state: Optional[dict]) -> str:
        """Apply a generic undo operation and return its user-facing result."""

    def delete_action(self, action: UndoAction) -> None:
        """Remove an action after it has been consumed."""

    def commit(self) -> None:
        """Commit the undo transaction."""

    def rollback(self) -> None:
        """Roll back a failed undo transaction."""


def undo_last_action(
    repository: UndoExecutionRepository,
    user_id: UUID,
    company_id: Optional[str],
) -> dict:
    """Execute and consume the user's latest undo action."""
    action = repository.latest_action(user_id)
    if not action:
        return {"success": False, "message": "Can no longer undo"}

    entity_title = action.entity_title or action.table_name
    before_state = json.loads(action.before_state) if action.before_state else None

    if (
        action.action_type == "DELETE_FEATURE_BUNDLE"
        and action.table_name == "descriptive_feature_bundle"
    ):
        try:
            if not isinstance(before_state, dict):
                raise ValueError("Feature snapshot is missing or invalid.")
            if not before_state.get("feature"):
                raise ValueError("Feature snapshot does not contain the feature.")
            repository.restore_feature_bundle(action, before_state, company_id)
            repository.delete_action(action)
            repository.commit()
            return {"success": True, "message": f"Undid deletion of feature {entity_title}"}
        except Exception as exc:
            repository.rollback()
            return {
                "success": False,
                "message": f"Failed to restore feature {entity_title}: {str(exc)}",
            }

    try:
        message = repository.apply_action(action, before_state)
        repository.delete_action(action)
        repository.commit()
        return {"success": True, "message": message}
    except UnsupportedUndoTable as exc:
        repository.delete_action(action)
        repository.commit()
        return {"success": False, "message": f"Could not undo action for table {exc.table_name}"}
    except Exception as exc:
        repository.rollback()
        return {"success": False, "message": f"Failed to undo: {str(exc)}"}
