"""Application workflows for document creation and relationship cleanup."""

from dataclasses import dataclass
from typing import Any, Mapping, Optional, Protocol
from uuid import UUID


@dataclass(frozen=True)
class DocumentFileReference:
    filename: str
    file_path: str


@dataclass(frozen=True)
class PreparedDocumentUpload:
    metadata: Mapping[str, Any]
    content: bytes


class DocumentUploadStorage(Protocol):
    def store(self, original_filename: Optional[str], content: bytes) -> DocumentFileReference:
        """Store upload bytes and return the metadata reference."""


def prepare_document_upload(
    storage: DocumentUploadStorage,
    metadata: Mapping[str, Any],
    original_filename: Optional[str],
    content_type: Optional[str],
    content: bytes,
) -> PreparedDocumentUpload:
    """Combine caller metadata with generated upload metadata for a document record."""
    stored_file = storage.store(original_filename, content)
    record_data = dict(metadata)
    record_data.update(
        filename=stored_file.filename,
        original_filename=original_filename or "unknown",
        file_path=stored_file.file_path,
        file_size=len(content),
        content_type=content_type or "application/octet-stream",
    )
    return PreparedDocumentUpload(metadata=record_data, content=content)


class DocumentDeletionRepository(Protocol):
    def delete_document_blob(self, document_id: UUID) -> None:
        """Delete the binary blob owned by a document."""

    def delete_document_assignments(self, document_id: UUID) -> None:
        """Delete assignments that are owned by a document."""

    def delete_schedule_document_links(self, document_id: UUID) -> None:
        """Delete schedule links that are owned by a document."""

    def detach_document_from_chat_messages(self, document_id: UUID) -> None:
        """Preserve chat messages while clearing their optional document link."""


def delete_document_dependencies(
    repository: DocumentDeletionRepository,
    document_id: UUID,
) -> None:
    """Remove document-owned relationships and detach references before parent deletion."""
    repository.delete_document_blob(document_id)
    repository.delete_document_assignments(document_id)
    repository.delete_schedule_document_links(document_id)
    repository.detach_document_from_chat_messages(document_id)
