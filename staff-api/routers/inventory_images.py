"""HTTP endpoints for inventory image metadata and content."""

import os
import uuid
from uuid import UUID

import jwt as pyjwt
from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy import and_, func, update
from sqlalchemy.orm import Session
from sqlmodel import select

from database import get_session
from file_storage import resolve_upload_path
from models import (
    Inventory,
    InventoryImage,
    InventoryImageRead,
    InventoryImageUpdate,
    User,
)
from routers.auth import SECRET_KEY, get_current_user

router = APIRouter()


def _image_to_read(img: InventoryImage) -> InventoryImageRead:
    """Build InventoryImageRead from an ORM instance, setting has_file correctly."""
    return InventoryImageRead(
        id=img.id,
        inventory_id=img.inventory_id,
        image_url=img.image_url,
        file_path=img.file_path,
        file_name=img.file_name,
        mime_type=img.mime_type,
        has_file=(img.image_data is not None) or bool(img.file_path),
        is_primary=img.is_primary,
        sort_order=img.sort_order,
        created_at=img.created_at,
        updated_at=img.updated_at,
    )


@router.post("/inventory/{inventory_id}/images/url")
async def add_inventory_image_url(
    inventory_id: UUID,
    image_data: dict,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Add an image URL to an inventory item."""
    inventory = session.get(Inventory, inventory_id)
    if not inventory or (current_user.company_id and inventory.company_id != current_user.company_id):
        raise HTTPException(status_code=404, detail="Inventory item not found")

    existing_count = session.exec(
        select(func.count()).select_from(InventoryImage).where(
            InventoryImage.inventory_id == inventory_id
        )
    ).one()
    image = InventoryImage(
        inventory_id=inventory_id,
        image_url=image_data.get("image_url"),
        is_primary=image_data.get("is_primary", existing_count == 0),
        sort_order=image_data.get("sort_order", existing_count),
        company_id=inventory.company_id,
    )

    if image.is_primary:
        session.execute(
            update(InventoryImage)
            .where(InventoryImage.inventory_id == inventory_id)
            .values(is_primary=False)
        )

    session.add(image)
    session.commit()
    session.refresh(image)
    return _image_to_read(image)


@router.post("/inventory/{inventory_id}/images/upload")
async def upload_inventory_image_file(
    inventory_id: UUID,
    file: UploadFile,
    is_primary: bool = False,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Upload an image file for an inventory item. Bytes are stored directly in the database."""
    inventory = session.get(Inventory, inventory_id)
    if not inventory or (current_user.company_id and inventory.company_id != current_user.company_id):
        raise HTTPException(status_code=404, detail="Inventory item not found")

    allowed_types = ["image/jpeg", "image/png", "image/gif", "image/webp"]
    if file.content_type not in allowed_types:
        raise HTTPException(status_code=400, detail="Invalid file type. Only JPEG, PNG, GIF, and WebP are allowed.")

    max_size_bytes = 5 * 1024 * 1024
    content = await file.read()
    if len(content) > max_size_bytes:
        raise HTTPException(
            status_code=400,
            detail=f"File too large. Max 5MB. Current: {len(content) / 1024 / 1024:.1f}MB",
        )

    existing_count = session.exec(
        select(func.count()).select_from(InventoryImage).where(
            InventoryImage.inventory_id == inventory_id
        )
    ).one()
    image = InventoryImage(
        inventory_id=inventory_id,
        file_name=file.filename,
        mime_type=file.content_type,
        image_data=content,
        file_path=f"db://inventory-image/{uuid.uuid4()}",
        is_primary=is_primary or existing_count == 0,
        sort_order=existing_count,
        company_id=inventory.company_id,
    )

    if image.is_primary:
        session.execute(
            update(InventoryImage)
            .where(InventoryImage.inventory_id == inventory_id)
            .values(is_primary=False)
        )

    session.add(image)
    session.commit()
    session.refresh(image)
    return _image_to_read(image)


@router.get("/inventory/{inventory_id}/images")
async def get_inventory_images(
    inventory_id: UUID,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Get all images for an inventory item."""
    inventory = session.get(Inventory, inventory_id)
    if not inventory or (current_user.company_id and inventory.company_id != current_user.company_id):
        raise HTTPException(status_code=404, detail="Inventory item not found")

    stmt = select(InventoryImage).where(
        and_(
            InventoryImage.inventory_id == inventory_id,
            (InventoryImage.company_id == inventory.company_id) | (InventoryImage.company_id.is_(None)),
        )
    ).order_by(InventoryImage.sort_order)
    images = session.exec(stmt).all()
    return [_image_to_read(img) for img in images]


@router.put("/inventory/images/{image_id}")
async def update_inventory_image(
    image_id: UUID,
    image_data: InventoryImageUpdate,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Update an inventory image."""
    image = session.get(InventoryImage, image_id)
    if not image:
        raise HTTPException(status_code=404, detail="Image not found")

    inventory = session.get(Inventory, image.inventory_id)
    if not inventory or (current_user.company_id and inventory.company_id != current_user.company_id):
        raise HTTPException(status_code=404, detail="Image not found")

    update_data = image_data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(image, field, value)

    if image_data.is_primary:
        stmt = select(InventoryImage).where(
            and_(
                InventoryImage.inventory_id == image.inventory_id,
                InventoryImage.id != image_id,
            )
        )
        for other_image in session.exec(stmt).all():
            other_image.is_primary = False
            session.add(other_image)

    session.add(image)
    session.commit()
    session.refresh(image)
    return _image_to_read(image)


@router.delete("/inventory/images/{image_id}")
async def delete_inventory_image(
    image_id: UUID,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    """Delete an inventory image."""
    image = session.get(InventoryImage, image_id)
    if not image:
        raise HTTPException(status_code=404, detail="Image not found")

    inventory = session.get(Inventory, image.inventory_id)
    if not inventory or (current_user.company_id and inventory.company_id != current_user.company_id):
        raise HTTPException(status_code=404, detail="Image not found")

    if image.file_path and os.path.exists(image.file_path):
        try:
            os.remove(image.file_path)
        except OSError:
            pass

    session.delete(image)
    session.commit()
    return {"message": "Image deleted successfully"}


@router.get("/inventory/images/{image_id}/file")
async def serve_inventory_image_file(
    image_id: UUID,
    request: Request,
    session: Session = Depends(get_session),
):
    """Serve database-backed inventory image content with a legacy disk fallback."""
    auth_header = request.headers.get("Authorization", "")
    raw_token = auth_header[7:] if auth_header.startswith("Bearer ") else ""
    if not raw_token:
        raise HTTPException(status_code=401, detail="Not authenticated")

    try:
        claims = pyjwt.decode(raw_token, SECRET_KEY, algorithms=["HS256"])
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    image = session.get(InventoryImage, image_id)
    if not image:
        raise HTTPException(status_code=404, detail="Image not found")

    inventory = session.get(Inventory, image.inventory_id)
    if not inventory:
        raise HTTPException(status_code=404, detail="Inventory item not found")

    token_company_id = claims.get("company_id") if isinstance(claims, dict) else None
    if token_company_id and inventory.company_id != token_company_id:
        raise HTTPException(status_code=404, detail="Image not found")

    if image.image_data is not None:
        return Response(
            content=bytes(image.image_data),
            media_type=image.mime_type or "image/jpeg",
            headers={"Cache-Control": "private, max-age=86400"},
        )

    if image.file_path:
        path = resolve_upload_path(image.file_path)
        if os.path.exists(path):
            return FileResponse(path, media_type=image.mime_type or None, filename=image.file_name)

    raise HTTPException(status_code=404, detail="Image data not found")
