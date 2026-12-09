"""Persistence and local-file adapters for document content."""

import logging
import os
import uuid
from typing import Optional
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session, select

from application.document_lifecycle import DocumentFileReference
from file_storage import UPLOAD_DIR, resolve_upload_path
from models import DocumentBlob

logger = logging.getLogger(__name__)


def store_document_upload(
    original_filename: Optional[str],
    content: bytes,
    upload_dir: str = UPLOAD_DIR,
) -> DocumentFileReference:
    extension = os.path.splitext(original_filename or "")[1]
    filename = f"{uuid.uuid4()}{extension}"
    path = os.path.join(upload_dir, filename)
    try:
        with open(path, "wb") as file:
            file.write(content)
    except OSError:
        logger.warning("Could not save uploaded document to local storage.", exc_info=True)
        path = filename
    return DocumentFileReference(filename=filename, file_path=path)


class LocalDocumentUploadStorage:
    def __init__(self, upload_dir: str = UPLOAD_DIR):
        self._upload_dir = upload_dir

    def store(
        self,
        original_filename: Optional[str],
        content: bytes,
    ) -> DocumentFileReference:
        return store_document_upload(original_filename, content, self._upload_dir)


def write_document_file(
    file_path: str,
    content: bytes,
    upload_dir: str = UPLOAD_DIR,
) -> None:
    path = resolve_upload_path(file_path, upload_dir)
    try:
        os.makedirs(os.path.dirname(path) or upload_dir, exist_ok=True)
        with open(path, "wb") as file:
            file.write(content)
    except OSError:
        logger.warning("Could not write document content to local storage.", exc_info=True)


def delete_document_file(
    file_path: str,
    upload_dir: str = UPLOAD_DIR,
) -> None:
    path = resolve_upload_path(file_path, upload_dir)
    if not path or not os.path.exists(path):
        return
    try:
        os.remove(path)
    except OSError:
        logger.warning("Could not remove document from local storage.", exc_info=True)


def add_document_blob(session: Session, document_id: UUID, content: bytes) -> DocumentBlob:
    blob = DocumentBlob(document_id=document_id, data=content)
    session.add(blob)
    return blob


def commit_document_blob_copy(session: Session, document_id: UUID, content: bytes) -> None:
    """Save the database copy after the document metadata has been committed."""
    try:
        add_document_blob(session, document_id, content)
        session.commit()
    except SQLAlchemyError as exc:
        session.rollback()
        logger.warning(
            "Could not save the database copy of document %s (%s).", document_id, type(exc).__name__
        )


def upsert_document_blob(session: Session, document_id: UUID, content: bytes) -> DocumentBlob:
    blob = session.exec(select(DocumentBlob).where(DocumentBlob.document_id == document_id)).first()
    if blob is None:
        blob = DocumentBlob(document_id=document_id, data=content)
    else:
        blob.data = content
    session.add(blob)
    return blob
