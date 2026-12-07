import asyncio
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from starlette.datastructures import Headers, UploadFile

from models import Document, DocumentBlob, UserRole
from routers import document_files, isud
from starlette.datastructures import UploadFile as StarletteUploadFile


class FakeSession:
    def __init__(self, records=None, rows=()):
        self.records = records or {}
        self.rows = list(rows)
        self.added = []
        self.commits = 0
        self.rollbacks = 0

    def get(self, model, record_id):
        return self.records.get((model, record_id))

    def exec(self, _statement):
        return FakeResult(self.rows)

    def add(self, record):
        self.added.append(record)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def refresh(self, _record):
        pass


class FakeResult:
    def __init__(self, rows):
        self.rows = rows

    def first(self):
        return self.rows[0] if self.rows else None


class FakeDocumentCreationSession(FakeSession):
    def flush(self):
        pass


def test_main_app_keeps_document_file_route_contract():
    from main import app

    registered = {
        (route.path, method)
        for route in app.routes
        for method in getattr(route, "methods", ())
    }

    assert {
        ("/api/v1/documents/upload", "POST"),
        ("/api/v1/documents/{document_id}/file", "GET"),
        ("/api/v1/documents/{document_id}/download", "GET"),
        ("/api/v1/documents/{document_id}/content", "GET"),
        ("/api/v1/documents/{document_id}/content", "PUT"),
        ("/api/v1/documents/{document_id}/binary", "PUT"),
        ("/api/v1/documents/{document_id}/sign", "PUT"),
        ("/api/v1/documents/{document_id}/onlyoffice-config", "GET"),
        ("/api/v1/documents/{document_id}/onlyoffice-callback", "POST"),
        ("/api/v1/documents/{document_id}/assignments", "GET"),
        ("/api/v1/documents/{document_id}/assignments", "POST"),
        ("/api/v1/documents/{document_id}/assignments/{entity_id}", "DELETE"),
    } <= registered


def test_document_upload_keeps_disk_and_database_blob_copies(monkeypatch, tmp_path):
    session = FakeSession()
    user = SimpleNamespace(id=uuid4(), company_id="company-1")
    upload = UploadFile(
        filename="signed-agreement.pdf",
        file=BytesIO(b"document bytes"),
        headers=Headers({"content-type": "application/pdf"}),
    )
    monkeypatch.setattr(document_files, "_UPLOAD_DIR", str(tmp_path))

    result = asyncio.run(
        document_files.document_upload(
            upload,
            "Agreement",
            "client",
            str(uuid4()),
            None,
            session,
            user,
        )
    )

    document = next(record for record in session.added if isinstance(record, Document))
    blob = next(record for record in session.added if isinstance(record, DocumentBlob))
    assert result["id"] == str(document.id)
    assert document.file_path.startswith(str(tmp_path))
    assert (tmp_path / document.filename).read_bytes() == b"document bytes"
    assert blob.document_id == document.id
    assert blob.data == b"document bytes"
    assert session.commits == 2
    assert session.rollbacks == 0


def test_generic_multipart_document_create_uses_shared_storage(monkeypatch, tmp_path):
    upload = StarletteUploadFile(
        filename="legacy-upload.txt",
        file=BytesIO(b"created through ISUD"),
        headers=Headers({"content-type": "text/plain"}),
    )

    class MultipartRequest:
        headers = Headers({"content-type": "multipart/form-data; boundary=test"})

        async def form(self):
            return {"file": upload, "description": "Uploaded through generic CRUD"}

    session = FakeDocumentCreationSession()
    user = SimpleNamespace(id=uuid4(), company_id="company-1", role=UserRole.ADMIN)
    monkeypatch.setattr(isud, "UPLOAD_DIR", str(tmp_path))
    monkeypatch.setattr(isud, "get_model_class", lambda _table_name: Document)
    monkeypatch.setattr(isud, "_require_isud_permission", lambda *_args: None)
    monkeypatch.setattr(isud, "_sanitize_contact_verification_fields", lambda *_args: None)
    monkeypatch.setattr(isud, "_extract_entity_title", lambda *_args: "Document")
    monkeypatch.setattr(isud, "_record_undo_action", lambda **_kwargs: None)
    monkeypatch.setattr(isud, "_serialize_record", lambda record, *_args: {"id": str(record.id)})

    result = asyncio.run(
        isud.insert_with_file("documents", MultipartRequest(), session, user)
    )

    document = next(record for record in session.added if isinstance(record, Document))
    blob = next(record for record in session.added if isinstance(record, DocumentBlob))
    assert result == {"id": str(document.id)}
    assert document.description == "Uploaded through generic CRUD"
    assert document.company_id == "company-1"
    assert blob.document_id == document.id
    assert blob.data == b"created through ISUD"
    assert (tmp_path / document.filename).read_bytes() == b"created through ISUD"


def test_document_access_preserves_tenant_and_owner_rules():
    user_id = uuid4()
    document = SimpleNamespace(company_id="company-1", owner_id=user_id)
    owner = SimpleNamespace(
        company_id="company-1",
        id=user_id,
        role=UserRole.EMPLOYEE,
    )
    other_employee = SimpleNamespace(
        company_id="company-1",
        id=uuid4(),
        role=UserRole.EMPLOYEE,
    )
    other_company = SimpleNamespace(
        company_id="company-2",
        id=user_id,
        role=UserRole.EMPLOYEE,
    )

    document_files._require_document_access(document, owner, None)

    with pytest.raises(HTTPException) as forbidden:
        document_files._require_document_access(document, other_employee, None)
    assert forbidden.value.status_code == 403

    with pytest.raises(HTTPException) as hidden:
        document_files._require_document_access(document, other_company, None)
    assert hidden.value.status_code == 404


def test_document_file_download_restores_database_blob_to_disk(tmp_path, monkeypatch):
    document_id = uuid4()
    user_id = uuid4()
    doc = SimpleNamespace(
        id=document_id,
        company_id="company-1",
        owner_id=user_id,
        filename="stored.pdf",
        original_filename="agreement.pdf",
        file_path=str(tmp_path / "missing.pdf"),
        content_type="application/pdf",
    )
    blob = SimpleNamespace(data=b"document bytes")
    session = FakeSession(records={(Document, document_id): doc}, rows=[blob])
    user = SimpleNamespace(
        company_id="company-1",
        id=user_id,
        role=UserRole.EMPLOYEE,
    )
    monkeypatch.setattr(document_files, "_UPLOAD_DIR", str(tmp_path))

    response = asyncio.run(
        document_files._serve_document_file(document_id, True, session, user)
    )

    async def read_response():
        return b"".join([chunk async for chunk in response.body_iterator])

    assert asyncio.run(read_response()) == b"document bytes"
    restored_path = tmp_path / "stored.pdf"
    assert restored_path.read_bytes() == b"document bytes"
    assert doc.file_path == str(restored_path)
    assert session.commits == 1


def test_document_content_read_falls_back_to_database_blob(tmp_path, monkeypatch):
    document_id = uuid4()
    user_id = uuid4()
    doc = SimpleNamespace(
        id=document_id,
        company_id="company-1",
        owner_id=user_id,
        filename="stored.txt",
        original_filename="notes.txt",
        file_path=str(tmp_path / "missing.txt"),
        content_type="text/plain",
    )
    session = FakeSession(
        records={(Document, document_id): doc},
        rows=[SimpleNamespace(data=b"editable text")],
    )
    user = SimpleNamespace(
        company_id="company-1",
        id=user_id,
        role=UserRole.EMPLOYEE,
    )
    monkeypatch.setattr(document_files, "_UPLOAD_DIR", str(tmp_path))

    result = asyncio.run(document_files.document_get_content(document_id, session, user))

    assert result == {
        "content": "editable text",
        "content_type": "text/plain",
        "original_filename": "notes.txt",
    }

