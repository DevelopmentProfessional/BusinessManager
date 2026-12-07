"""Document upload, file, editing, signing, and assignment routes."""

import os
import secrets
import urllib.request
from datetime import datetime
from typing import Optional
from urllib.parse import urlparse
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from sqlmodel import select as sql_select

from database import get_session
from file_storage import UPLOAD_DIR, resolve_upload_path as _resolve_document_path
from infrastructure.document_storage import (
    add_document_blob,
    store_document_upload,
    upsert_document_blob,
    write_document_file,
)
from models import Document, DocumentBlob, DocumentAssignment, DocumentAssignmentRead, User
from routers.auth import get_current_user


router = APIRouter()
_UPLOAD_DIR = os.path.normpath(UPLOAD_DIR)


def _require_document_access(doc: Document, current_user: User, session, write: bool = False) -> None:
    if current_user.company_id and doc.company_id != current_user.company_id:
        raise HTTPException(status_code=404, detail="Document not found")
    if current_user.role.value in {"admin", "manager"} or doc.owner_id == current_user.id:
        return
    raise HTTPException(status_code=403, detail="You are not authorized to access this document")


@router.post("/api/v1/documents/upload", tags=["documents"])
async def document_upload(
    file: UploadFile = File(...),
    description: Optional[str] = Form(None),
    entity_type: Optional[str] = Form(None),
    entity_id: Optional[str] = Form(None),
    category_id: Optional[str] = Form(None),
    session=Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Upload a file and create a document record. Metadata CRUD is via isud."""
    # Read file contents into memory
    contents = await file.read()
    file_size = len(contents)
    stored_file = store_document_upload(file.filename, contents, _UPLOAD_DIR)
    unique_filename = stored_file.filename
    path = stored_file.file_path

    parsed_entity_id = UUID(entity_id) if entity_id else None
    parsed_category_id = UUID(category_id) if category_id else None
    doc = Document(
        filename=unique_filename,
        original_filename=file.filename or "unknown",
        file_path=path,
        file_size=file_size,
        content_type=file.content_type or "application/octet-stream",
        description=description,
        entity_type=entity_type,
        entity_id=parsed_entity_id,
        category_id=parsed_category_id,
        owner_id=current_user.id,
        company_id=current_user.company_id or "",
    )
    session.add(doc)
    try:
        session.commit()
    except Exception as e:
        session.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")
    session.refresh(doc)

    # Capture response before blob save (blob failure may invalidate session objects)
    doc_response = doc.model_dump(mode='json')

    # Save file data to DocumentBlob (survives filesystem wipes / redeploys)
    try:
        add_document_blob(session, doc.id, contents)
        session.commit()
    except Exception:
        session.rollback()

    return doc_response


async def _serve_document_file(
    document_id: UUID,
    download: bool,
    session,
    current_user: User,
):
    """Shared helper: serve a document file inline or as attachment.

    Tries the filesystem first (fast). If the file isn't on disk, falls back
    to the DocumentBlob table in the database (reliable across redeploys).
    """
    from starlette.responses import Response as StarletteResponse

    doc = session.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    _require_document_access(doc, current_user, session)

    disposition = "attachment" if download else "inline"

    # Try filesystem first
    path = _resolve_document_path(doc.file_path, _UPLOAD_DIR)
    if os.path.exists(path):
        return FileResponse(
            path,
            filename=doc.original_filename,
            media_type=doc.content_type,
            headers={"Content-Disposition": f'{disposition}; filename="{doc.original_filename}"'},
        )

    # Fallback: serve from database blob
    blob = session.exec(
        sql_select(DocumentBlob).where(DocumentBlob.document_id == document_id)
    ).first()
    if not blob:
        raise HTTPException(status_code=404, detail="File not found (not on disk or in database)")

    # Optionally restore file to disk for future fast access
    try:
        restore_path = os.path.join(_UPLOAD_DIR, doc.filename)
        os.makedirs(_UPLOAD_DIR, exist_ok=True)
        with open(restore_path, "wb") as f:
            f.write(blob.data)
        # Update stored path if it changed
        if doc.file_path != restore_path:
            doc.file_path = restore_path
            session.add(doc)
            session.commit()
    except OSError:
        pass  # Disk restore failed; serve from memory

    # Use StreamingResponse for proper binary data handling
    from starlette.responses import StreamingResponse
    import io
    
    return StreamingResponse(
        iter([blob.data]),
        media_type=doc.content_type or "application/octet-stream",
        headers={
            "Content-Disposition": f'{disposition}; filename="{doc.original_filename}"',
            "Content-Length": str(len(blob.data)),
        },
    )


@router.get("/api/v1/documents/{document_id}/file", tags=["documents"])
async def document_serve_file(
    document_id: UUID,
    session=Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Serve the document file inline for in-browser viewing."""
    return await _serve_document_file(document_id, download=False, session=session, current_user=current_user)


@router.get("/api/v1/documents/{document_id}/download", tags=["documents"])
async def document_download(
    document_id: UUID,
    download: bool = Query(True, description="Force download"),
    session=Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Download the document file as an attachment."""
    return await _serve_document_file(document_id, download=download, session=session, current_user=current_user)


@router.get("/api/v1/documents/{document_id}/content", tags=["documents"])
async def document_get_content(
    document_id: UUID,
    session=Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Read document file as text for in-browser editing."""
    doc = session.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    _require_document_access(doc, current_user, session)

    raw_bytes = None
    path = _resolve_document_path(doc.file_path, _UPLOAD_DIR)

    if os.path.exists(path):
        file_size = os.path.getsize(path)
        if file_size > 5 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="File too large for browser editing (max 5 MB).")
        with open(path, "rb") as f:
            raw_bytes = f.read()
    else:
        # Fallback: read from database blob
        blob = session.exec(
            sql_select(DocumentBlob).where(DocumentBlob.document_id == document_id)
        ).first()
        if not blob:
            raise HTTPException(status_code=404, detail="File not found (not on disk or in database)")
        if len(blob.data) > 5 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="File too large for browser editing (max 5 MB).")
        raw_bytes = blob.data

    # Decode bytes to text
    try:
        content = raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        try:
            content = raw_bytes.decode("latin-1")
        except Exception:
            raise HTTPException(status_code=400, detail="File is not a text file and cannot be edited in the browser.")

    return {"content": content, "content_type": doc.content_type, "original_filename": doc.original_filename}


@router.put("/api/v1/documents/{document_id}/content", tags=["documents"])
async def document_save_content(
    document_id: UUID,
    body: dict,
    session=Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Save edited document content back to disk and database."""
    doc = session.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    _require_document_access(doc, current_user, session, write=True)
    content = body.get("content")
    if content is None:
        raise HTTPException(status_code=400, detail="Content is required")
    new_content_type = body.get("content_type")
    content_bytes = content.encode("utf-8")
    file_size = len(content_bytes)

    # Save to disk (best-effort)
    write_document_file(doc.file_path, content_bytes, _UPLOAD_DIR)

    # Update document metadata
    doc.file_size = file_size
    if new_content_type:
        doc.content_type = new_content_type

    # Update or create DocumentBlob
    upsert_document_blob(session, document_id, content_bytes)

    try:
        session.add(doc)
        session.commit()
        session.refresh(doc)
    except Exception as e:
        session.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")
    return {"success": True, "file_size": file_size, "content_type": doc.content_type}


@router.put("/api/v1/documents/{document_id}/binary", tags=["documents"])
async def document_save_binary(
    document_id: UUID,
    file: UploadFile = File(...),
    content_type: Optional[str] = Form(None),
    session=Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Save binary file content back to an existing document record (DOCX, XLSX, etc.)."""
    doc = session.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    _require_document_access(doc, current_user, session, write=True)

    contents = await file.read()
    file_size = len(contents)

    # Save to disk (best-effort)
    write_document_file(doc.file_path, contents, _UPLOAD_DIR)

    # Update document metadata
    doc.file_size = file_size
    if content_type:
        doc.content_type = content_type

    # Update or create DocumentBlob
    upsert_document_blob(session, document_id, contents)

    try:
        session.add(doc)
        session.commit()
        session.refresh(doc)
    except Exception as e:
        session.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")
    return {"success": True, "file_size": file_size, "content_type": doc.content_type}


@router.put("/api/v1/documents/{document_id}/sign", tags=["documents"])
async def document_sign(
    document_id: UUID,
    session=Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Sign a document using the authenticated user's saved signature."""
    doc = session.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    _require_document_access(doc, current_user, session, write=True)

    if not current_user.signature_data:
        raise HTTPException(
            status_code=400,
            detail="No signature saved. Please create a signature in your employee profile first."
        )

    doc.is_signed = True
    doc.signed_by = f"{current_user.first_name} {current_user.last_name}"
    doc.signed_at = datetime.utcnow()
    doc.signature_image = current_user.signature_data
    doc.signed_by_user_id = current_user.id
    doc.updated_at = datetime.utcnow()

    try:
        session.add(doc)
        session.commit()
        session.refresh(doc)
    except Exception as e:
        session.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")

    return {
        "success": True,
        "signed_by": doc.signed_by,
        "signed_at": str(doc.signed_at),
        "signature_image": doc.signature_image,
    }


@router.get("/api/v1/documents/{document_id}/onlyoffice-config", tags=["documents"])
async def document_onlyoffice_config(
    document_id: UUID,
    request: Request,
    session=Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Return OnlyOffice editor config for a document."""
    doc = session.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    _require_document_access(doc, current_user, session, write=True)

    base_url = str(request.base_url).rstrip("/")
    file_url = f"{base_url}/api/v1/documents/{document_id}/file"
    callback_url = f"{base_url}/api/v1/documents/{document_id}/onlyoffice-callback"

    ext = os.path.splitext(doc.original_filename or "")[1].lstrip(".").lower()
    if ext in ("xlsx", "xls", "csv"):
        document_type = "cell"
    elif ext in ("pptx", "ppt"):
        document_type = "slide"
    else:
        document_type = "word"

    key_parts = [
        str(doc.id),
        (doc.updated_at or doc.created_at).isoformat() if (doc.updated_at or doc.created_at) else "0",
        str(doc.file_size or 0),
    ]
    doc_key = "-".join(key_parts)

    return {
        "documentType": document_type,
        "document": {
            "title": doc.original_filename,
            "url": file_url,
            "fileType": ext or "docx",
            "key": doc_key,
        },
        "editorConfig": {
            "mode": "edit",
            "callbackUrl": callback_url,
            "user": {
                "id": str(current_user.id),
                "name": f"{current_user.first_name} {current_user.last_name}",
            },
        },
    }


@router.post("/api/v1/documents/{document_id}/onlyoffice-callback", tags=["documents"])
async def document_onlyoffice_callback(
    document_id: UUID,
    request: Request,
    session=Depends(get_session),
):
    """OnlyOffice callback to persist edited content."""
    callback_secret = os.getenv("ONLYOFFICE_CALLBACK_SECRET", "").strip()
    supplied_secret = request.headers.get("X-OnlyOffice-Secret", "")
    if not callback_secret or not secrets.compare_digest(supplied_secret, callback_secret):
        raise HTTPException(status_code=401, detail="Invalid OnlyOffice callback credentials")
    payload = await request.json()
    status = payload.get("status")

    # 2 = ready for saving, 6 = force save
    if status not in (2, 6):
        return {"error": 0}

    file_url = payload.get("url")
    if not file_url:
        return {"error": 1}

    doc = session.get(Document, document_id)
    if not doc:
        return {"error": 1}

    parsed_url = urlparse(file_url)
    allowed_hosts = {
        host.strip().lower()
        for host in os.getenv("ONLYOFFICE_ALLOWED_HOSTS", "").split(",")
        if host.strip()
    }
    if parsed_url.scheme != "https" or not parsed_url.hostname or parsed_url.hostname.lower() not in allowed_hosts:
        return {"error": 1}
    try:
        with urllib.request.urlopen(file_url, timeout=15) as response:
            data = response.read(10 * 1024 * 1024 + 1)
            if len(data) > 10 * 1024 * 1024:
                return {"error": 1}
    except Exception:
        return {"error": 1}

    # Save to disk (best-effort)
    write_document_file(doc.file_path, data, _UPLOAD_DIR)

    # Update document metadata and blob
    doc.file_size = len(data)
    doc.updated_at = datetime.utcnow()

    upsert_document_blob(session, document_id, data)

    try:
        session.add(doc)
        session.commit()
    except Exception:
        session.rollback()
        return {"error": 1}

    return {"error": 0}


# ─── 8b DOCUMENT ASSIGNMENT ENDPOINTS ─────────────────────────────────────────
# --- Document Assignment Endpoints ---

@router.get("/api/v1/documents/{document_id}/assignments", tags=["documents"])
async def list_document_assignments(
    document_id: UUID,
    session=Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """List all entity assignments for a document."""
    doc = session.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    stmt = sql_select(DocumentAssignment).where(
        DocumentAssignment.document_id == document_id
    )
    if current_user.company_id:
        stmt = stmt.where(DocumentAssignment.company_id == current_user.company_id)
    assignments = session.exec(stmt).all()
    return [DocumentAssignmentRead.model_validate(a).model_dump(mode="json") for a in assignments]


@router.post("/api/v1/documents/{document_id}/assignments", tags=["documents"])
async def add_document_assignment(
    document_id: UUID,
    body: dict,
    session=Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Link a document to an entity (employee, client, or inventory item)."""
    doc = session.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    entity_type = body.get("entity_type", "employee")
    entity_id = body.get("entity_id")
    if not entity_id:
        raise HTTPException(status_code=400, detail="entity_id is required")

    assignment = DocumentAssignment(
        document_id=document_id,
        entity_type=entity_type,
        entity_id=UUID(entity_id) if isinstance(entity_id, str) else entity_id,
        assigned_by=body.get("assigned_by"),
        notes=body.get("notes"),
        company_id=current_user.company_id or "",
    )
    session.add(assignment)
    session.commit()
    session.refresh(assignment)
    return DocumentAssignmentRead.model_validate(assignment).model_dump(mode="json")


@router.delete("/api/v1/documents/{document_id}/assignments/{entity_id}", tags=["documents"])
async def remove_document_assignment(
    document_id: UUID,
    entity_id: UUID,
    entity_type: str = Query("employee"),
    session=Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Remove an entity assignment from a document."""
    stmt = sql_select(DocumentAssignment).where(
        DocumentAssignment.document_id == document_id,
        DocumentAssignment.entity_id == entity_id,
        DocumentAssignment.entity_type == entity_type,
    )
    if current_user.company_id:
        stmt = stmt.where(DocumentAssignment.company_id == current_user.company_id)
    assignment = session.exec(stmt).first()
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")
    session.delete(assignment)
    session.commit()
    return {"deleted": True}


