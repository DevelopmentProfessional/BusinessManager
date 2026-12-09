from types import SimpleNamespace
from uuid import uuid4

from application.document_lifecycle import (
    DocumentFileReference,
    delete_document_dependencies,
    prepare_document_upload,
)
from routers.isud import _cascade_delete


class FakeDocumentDeletionRepository:
    def __init__(self):
        self.calls = []

    def delete_document_blob(self, document_id):
        self.calls.append(("blob", document_id))

    def delete_document_assignments(self, document_id):
        self.calls.append(("assignments", document_id))

    def delete_schedule_document_links(self, document_id):
        self.calls.append(("schedule-links", document_id))

    def detach_document_from_chat_messages(self, document_id):
        self.calls.append(("chat-links", document_id))


class FakeDocumentUploadStorage:
    def store(self, original_filename, content):
        assert original_filename == "source.pdf"
        assert content == b"pdf content"
        return DocumentFileReference("stored.pdf", "uploads/stored.pdf")


class Result:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return self.rows


class FakeSession:
    def __init__(self, results):
        self.results = iter(results)
        self.deleted = []
        self.added = []

    def exec(self, _statement):
        return Result(next(self.results))

    def delete(self, record):
        self.deleted.append(record)

    def add(self, record):
        self.added.append(record)


def test_document_dependency_use_case_preserves_cleanup_order():
    repository = FakeDocumentDeletionRepository()
    document_id = uuid4()

    delete_document_dependencies(repository, document_id)

    assert repository.calls == [
        ("blob", document_id),
        ("assignments", document_id),
        ("schedule-links", document_id),
        ("chat-links", document_id),
    ]


def test_document_upload_workflow_maps_file_and_form_metadata():
    prepared = prepare_document_upload(
        FakeDocumentUploadStorage(),
        metadata={"description": "Client agreement", "category_id": "category-id"},
        original_filename="source.pdf",
        content_type="application/pdf",
        content=b"pdf content",
    )

    assert prepared.metadata == {
        "description": "Client agreement",
        "category_id": "category-id",
        "filename": "stored.pdf",
        "original_filename": "source.pdf",
        "file_path": "uploads/stored.pdf",
        "file_size": len(b"pdf content"),
        "content_type": "application/pdf",
    }
    assert prepared.content == b"pdf content"


def test_isud_document_cascade_deletes_owned_rows_and_detaches_chat_references():
    document_id = uuid4()
    blob = SimpleNamespace(document_id=document_id)
    assignment = SimpleNamespace(document_id=document_id)
    schedule_link = SimpleNamespace(document_id=document_id)
    chat_message = SimpleNamespace(document_id=document_id)
    session = FakeSession(
        ([blob], [assignment], [schedule_link], [chat_message])
    )

    _cascade_delete(session, "documents", document_id, None)

    assert session.deleted == [blob, assignment, schedule_link]
    assert chat_message.document_id is None
    assert session.added == [chat_message]
