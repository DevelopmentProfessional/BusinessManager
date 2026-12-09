"""SQLModel adapter for document deletion relationships."""

from uuid import UUID

from sqlmodel import Session, select

from models import ChatMessage, DocumentAssignment, DocumentBlob, ScheduleDocument


class SqlModelDocumentDeletionRepository:
    def __init__(self, session: Session):
        self._session = session

    def delete_document_blob(self, document_id: UUID) -> None:
        rows = self._session.exec(
            select(DocumentBlob).where(DocumentBlob.document_id == document_id)
        ).all()
        for row in rows:
            self._session.delete(row)

    def delete_document_assignments(self, document_id: UUID) -> None:
        rows = self._session.exec(
            select(DocumentAssignment).where(DocumentAssignment.document_id == document_id)
        ).all()
        for row in rows:
            self._session.delete(row)

    def delete_schedule_document_links(self, document_id: UUID) -> None:
        rows = self._session.exec(
            select(ScheduleDocument).where(ScheduleDocument.document_id == document_id)
        ).all()
        for row in rows:
            self._session.delete(row)

    def detach_document_from_chat_messages(self, document_id: UUID) -> None:
        rows = self._session.exec(
            select(ChatMessage).where(ChatMessage.document_id == document_id)
        ).all()
        for row in rows:
            row.document_id = None
            self._session.add(row)
