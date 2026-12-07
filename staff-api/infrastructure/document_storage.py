"""Persistence and local-file adapters for document content."""

import logging
import os
import uuid
from dataclasses import dataclass
from typing import Optional
from uuid import UUID

from sqlmodel import Session, select

from file_storage import UPLOAD_DIR, resolve_upload_path
from models import DocumentBlob

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class StoredDocumentFile:
    filename: str
    file_path: str


def store_document_upload(
    original_filename: Optional[str],
    content: bytes,
    upload_dir: str = UPLOAD_DIR,
) -> StoredDocumentFile:
    extension = os.path.splitext(original_filename or "")[1]
    filename = f"{uuid.uuid4()}{extension}"
    path = os.path.join(upload_dir, filename)
    try:
        with open(path, "wb") as file:
            file.write(content)
    except OSError:
        logger.warning("Could not save uploaded document to local storage.", exc_info=True)
        path = filename
    return StoredDocumentFile(filename=filename, file_path=path)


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


def upsert_document_blob(session: Session, document_id: UUID, content: bytes) -> DocumentBlob:
    blob = session.exec(
        select(DocumentBlob).where(DocumentBlob.document_id == document_id)
    ).first()
    if blob is None:
        blob = DocumentBlob(document_id=document_id, data=content)
    else:
        blob.data = content
    session.add(blob)
    return blob
