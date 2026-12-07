from uuid import uuid4

from infrastructure.document_storage import (
    add_document_blob,
    delete_document_file,
    store_document_upload,
    upsert_document_blob,
    write_document_file,
)
from models import DocumentBlob


class Result:
    def __init__(self, value=None):
        self.value = value

    def first(self):
        return self.value


class BlobSession:
    def __init__(self, existing=None):
        self.existing = existing
        self.added = []

    def exec(self, _statement):
        return Result(self.existing)

    def add(self, record):
        self.added.append(record)


def test_store_document_upload_keeps_extension_and_content(tmp_path):
    stored = store_document_upload("agreement.pdf", b"pdf bytes", str(tmp_path))

    assert stored.filename.endswith(".pdf")
    assert (tmp_path / stored.filename).read_bytes() == b"pdf bytes"
    assert stored.file_path == str(tmp_path / stored.filename)


def test_write_and_delete_document_file_resolve_legacy_upload_path(tmp_path):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    existing = upload_dir / "legacy.txt"
    existing.write_bytes(b"old")

    write_document_file("legacy/path/legacy.txt", b"updated", str(upload_dir))
    assert existing.read_bytes() == b"updated"

    delete_document_file("legacy/path/legacy.txt", str(upload_dir))
    assert not existing.exists()


def test_add_and_upsert_document_blob_keep_session_transaction_owned_by_caller():
    document_id = uuid4()
    session = BlobSession()

    created = add_document_blob(session, document_id, b"initial")
    updated = upsert_document_blob(session, document_id, b"replacement")

    assert created.document_id == document_id
    assert created.data == b"initial"
    assert updated.document_id == document_id
    assert updated.data == b"replacement"
    assert len(session.added) == 2
    assert isinstance(session.added[0], DocumentBlob)


def test_upsert_document_blob_updates_existing_record():
    existing = DocumentBlob(document_id=uuid4(), data=b"old")
    session = BlobSession(existing)

    result = upsert_document_blob(session, existing.document_id, b"new")

    assert result is existing
    assert existing.data == b"new"
    assert session.added == [existing]
