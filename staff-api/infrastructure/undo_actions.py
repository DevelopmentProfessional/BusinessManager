"""SQLModel persistence adapter for undo action history."""

from sqlmodel import Session, select

from application.undo_actions import UndoActionData
from models import UserUndoAction


class SqlModelUndoActionRepository:
    def __init__(self, session: Session):
        self._session = session

    def record(self, action: UndoActionData, max_actions: int) -> None:
        undo = UserUndoAction(
            user_id=action.user_id,
            action_type=action.action_type,
            table_name=action.table_name,
            record_id=action.record_id,
            entity_title=action.entity_title,
            before_state=action.before_state,
            created_at=action.created_at,
        )
        self._session.add(undo)
        self._session.flush()

        recent_actions = self._session.exec(
            select(UserUndoAction)
            .where(UserUndoAction.user_id == action.user_id)
            .order_by(UserUndoAction.created_at.desc())
        ).all()
        for extra_action in recent_actions[max_actions:]:
            self._session.delete(extra_action)
