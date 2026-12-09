"""Application workflow for recording and retaining undo actions."""

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Optional, Protocol
from uuid import UUID

logger = logging.getLogger(__name__)

UNDO_EXCLUDED_TABLES = {"user_undo_action", "document_blob", "schema_migration", "audit_log"}
MAX_UNDO_ACTIONS = 10


@dataclass(frozen=True)
class UndoActionData:
    user_id: UUID
    action_type: str
    table_name: str
    record_id: str
    entity_title: Optional[str]
    before_state: Optional[str]
    created_at: datetime


class UndoActionRepository(Protocol):
    def record(self, action: UndoActionData, max_actions: int) -> None:
        """Persist an undo action and retain only the user's most recent actions."""


def record_undo_action(
    repository: UndoActionRepository,
    user_id: UUID,
    action_type: str,
    table_name: str,
    record_id: str,
    entity_title: Optional[str] = None,
    before_state: Optional[str] = None,
) -> None:
    """Record an undo action unless the table is intentionally excluded."""
    if table_name.lower() in UNDO_EXCLUDED_TABLES:
        return

    action = UndoActionData(
        user_id=user_id,
        action_type=action_type,
        table_name=table_name,
        record_id=str(record_id),
        entity_title=entity_title,
        before_state=before_state,
        created_at=datetime.utcnow(),
    )
    try:
        repository.record(action, MAX_UNDO_ACTIONS)
    except Exception as exc:
        logger.warning("Failed to record undo action for %s: %s", table_name, exc)
