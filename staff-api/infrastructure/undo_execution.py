"""SQLModel persistence adapter for undo execution."""

from datetime import datetime
from typing import Callable, Optional, Type
from uuid import UUID

from sqlmodel import Session, SQLModel, select

from application.undo_execution import UndoAction, UnsupportedUndoTable
from models import (
    DescriptiveFeature,
    FeatureOption,
    InventoryFeature,
    InventoryFeatureCombination,
    InventoryFeatureOptionData,
    UserUndoAction,
)


class SqlModelUndoExecutionRepository:
    def __init__(self, session: Session, model_resolver: Callable[[str], Type[SQLModel]]):
        self._session = session
        self._model_resolver = model_resolver
        self._latest_action_record: Optional[UserUndoAction] = None

    def latest_action(self, user_id: UUID) -> Optional[UndoAction]:
        action = self._session.exec(
            select(UserUndoAction)
            .where(UserUndoAction.user_id == user_id)
            .order_by(UserUndoAction.created_at.desc())
        ).first()
        if action is None:
            return None
        self._latest_action_record = action
        return UndoAction(
            id=action.id,
            action_type=action.action_type,
            table_name=action.table_name,
            record_id=action.record_id,
            entity_title=action.entity_title,
            before_state=action.before_state,
        )

    def restore_feature_bundle(
        self,
        action: UndoAction,
        before_state: dict,
        company_id: Optional[str],
    ) -> None:
        if before_state["feature"][0].get("company_id") != company_id:
            raise ValueError("Feature snapshot belongs to another company.")
        if self._session.get(DescriptiveFeature, UUID(action.record_id)):
            raise ValueError("A feature with this ID already exists.")

        model_by_snapshot_key = {
            "feature": DescriptiveFeature,
            "options": FeatureOption,
            "inventory_features": InventoryFeature,
            "option_data": InventoryFeatureOptionData,
            "combinations": InventoryFeatureCombination,
        }
        for key in ("feature", "options", "inventory_features", "option_data", "combinations"):
            rows = before_state.get(key, [])
            if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
                raise ValueError(f"Feature snapshot section '{key}' is invalid.")
            for row in rows:
                self._session.add(model_by_snapshot_key[key](**row))

    def apply_action(self, action: UndoAction, before_state: Optional[dict]) -> str:
        try:
            model_class = self._model_resolver(action.table_name)
        except Exception as exc:
            raise UnsupportedUndoTable(action.table_name) from exc

        if action.action_type == "INSERT":
            record = self._session.get(model_class, UUID(action.record_id))
            if record:
                self._session.delete(record)
                action_text = f"Undid creation of {action.entity_title or action.table_name}"
            else:
                action_text = f"Undid creation of {action.entity_title or action.table_name} (record already removed)"

        elif action.action_type == "DELETE":
            if before_state:
                restored_data = self._restore_column_values(model_class, before_state)
                self._session.add(model_class(**restored_data))
                action_text = f"Undid deletion of {action.entity_title or action.table_name}"
            else:
                action_text = (
                    f"Could not restore {action.entity_title or action.table_name} (no snapshot)"
                )

        elif action.action_type == "UPDATE":
            record = self._session.get(model_class, UUID(action.record_id))
            if record and before_state:
                restored_data = self._restore_column_values(
                    model_class, before_state, exclude=("id", "created_at")
                )
                for column_name, value in restored_data.items():
                    setattr(record, column_name, value)
                if hasattr(record, "updated_at"):
                    record.updated_at = datetime.utcnow()
                self._session.add(record)
                action_text = f"Undid update of {action.entity_title or action.table_name}"
            else:
                action_text = f"Could not restore {action.entity_title or action.table_name} (record not found or no snapshot)"

        return action_text

    @staticmethod
    def _restore_column_values(
        model_class: Type[SQLModel],
        snapshot: dict,
        exclude: tuple = (),
    ) -> dict:
        restored_data = {}
        for column in model_class.__table__.columns:
            if column.name not in snapshot or column.name in exclude:
                continue
            value = snapshot[column.name]
            if value is not None and "UUID" in str(column.type).upper():
                try:
                    value = UUID(str(value))
                except Exception:
                    pass
            elif value is not None and (
                "DATE" in str(column.type).upper() or "TIME" in str(column.type).upper()
            ):
                try:
                    value = datetime.fromisoformat(str(value))
                except Exception:
                    pass
            restored_data[column.name] = value
        return restored_data

    def delete_action(self, action: UndoAction) -> None:
        record = self._latest_action_record
        if record is None or record.id != action.id:
            record = self._session.get(UserUndoAction, action.id)
        self._session.delete(record)

    def commit(self) -> None:
        self._session.commit()

    def rollback(self) -> None:
        self._session.rollback()
