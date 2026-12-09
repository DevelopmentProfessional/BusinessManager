import json
from uuid import uuid4

from models import Document, DocumentBlob
from routers import isud, isud_serialization


def test_isud_serializer_compatibility_alias_and_document_read_shape():
    document = Document(
        filename="stored.pdf",
        original_filename="agreement.pdf",
        file_path="uploads/stored.pdf",
        file_size=12,
        content_type="application/pdf",
        company_id="company-1",
    )

    serialized = isud._serialize_record(document, "documents")

    assert isud._serialize_record is isud_serialization._serialize_record
    assert serialized["id"] == str(document.id)
    assert serialized["original_filename"] == "agreement.pdf"
    assert serialized["file_size"] == 12
    assert "company_id" not in serialized


def test_undo_row_serialization_keeps_uuids_and_hides_blob_bytes():
    blob = DocumentBlob(document_id=uuid4(), data=b"sensitive file bytes")

    serialized = json.loads(isud._serialize_row_to_json(blob))

    assert serialized["id"] == str(blob.id)
    assert serialized["document_id"] == str(blob.document_id)
    assert serialized["data"] is None
