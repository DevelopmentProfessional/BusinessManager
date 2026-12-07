import asyncio
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4

import jwt
import pytest
from fastapi import FastAPI, HTTPException
from starlette.datastructures import Headers, UploadFile
from starlette.requests import Request

from models import Inventory, InventoryImage, InventoryImageUpdate
from routers import isud
from routers.inventory_images import (
    add_inventory_image_url,
    delete_inventory_image,
    serve_inventory_image_file,
    update_inventory_image,
    upload_inventory_image_file,
)


class _Result:
    def __init__(self, rows=()):
        self.rows = rows

    def one(self):
        return 0

    def all(self):
        return list(self.rows)


class _Session:
    def __init__(self, inventory, images=()):
        self.inventory = inventory
        self.images = {image.id: image for image in images}
        self.added = []
        self.executed = []
        self.deleted = []

    def get(self, model, record_id):
        if model is Inventory and record_id == self.inventory.id:
            return self.inventory
        if model is InventoryImage:
            return self.images.get(record_id)
        return None

    def exec(self, _statement):
        return _Result()

    def execute(self, statement):
        self.executed.append(statement)

    def add(self, record):
        self.added.append(record)

    def delete(self, record):
        self.deleted.append(record)

    def commit(self):
        pass

    def refresh(self, _record):
        pass


def test_inventory_image_routes_keep_the_existing_isud_paths_and_methods():
    app = FastAPI()
    app.include_router(isud.router, prefix="/api/v1/isud")
    registered = {
        (route.path, method)
        for route in app.routes
        for method in getattr(route, "methods", ())
    }

    assert {
        ("/api/v1/isud/inventory/{inventory_id}/images/url", "POST"),
        ("/api/v1/isud/inventory/{inventory_id}/images/upload", "POST"),
        ("/api/v1/isud/inventory/{inventory_id}/images", "GET"),
        ("/api/v1/isud/inventory/images/{image_id}", "PUT"),
        ("/api/v1/isud/inventory/images/{image_id}", "DELETE"),
        ("/api/v1/isud/inventory/images/{image_id}/file", "GET"),
    } <= registered


def test_add_inventory_image_url_preserves_primary_default_and_company_scope():
    inventory = SimpleNamespace(id=uuid4(), company_id="company-1")
    session = _Session(inventory)
    user = SimpleNamespace(company_id="company-1")

    result = asyncio.run(
        add_inventory_image_url(
            inventory.id,
            {"image_url": "https://example.test/image.png"},
            session,
            user,
        )
    )

    created = next(record for record in session.added if isinstance(record, InventoryImage))
    assert result.image_url == "https://example.test/image.png"
    assert not result.has_file
    assert created.inventory_id == inventory.id
    assert created.company_id == inventory.company_id
    assert created.is_primary
    assert created.sort_order == 0
    assert session.executed


def test_add_inventory_image_url_hides_inventory_from_another_company():
    inventory = SimpleNamespace(id=uuid4(), company_id="company-1")
    session = _Session(inventory)
    user = SimpleNamespace(company_id="company-2")

    with pytest.raises(HTTPException) as error:
        asyncio.run(
            add_inventory_image_url(
                inventory.id,
                {"image_url": "https://example.test/image.png"},
                session,
                user,
            )
        )

    assert error.value.status_code == 404
    assert not session.added


def test_upload_inventory_image_stores_bytes_and_keeps_database_marker_path():
    inventory = SimpleNamespace(id=uuid4(), company_id="company-1")
    session = _Session(inventory)
    user = SimpleNamespace(company_id="company-1")
    upload = UploadFile(
        filename="photo.png",
        file=BytesIO(b"image-bytes"),
        headers=Headers({"content-type": "image/png"}),
    )

    result = asyncio.run(
        upload_inventory_image_file(inventory.id, upload, False, session, user)
    )

    image = next(record for record in session.added if isinstance(record, InventoryImage))
    assert result.has_file
    assert image.image_data == b"image-bytes"
    assert image.mime_type == "image/png"
    assert image.is_primary
    assert image.file_path.startswith("db://inventory-image/")


def test_update_and_delete_inventory_image_keep_company_ownership_checks():
    inventory = SimpleNamespace(id=uuid4(), company_id="company-1")
    image = InventoryImage(inventory_id=inventory.id, company_id=inventory.company_id)
    session = _Session(inventory, [image])
    user = SimpleNamespace(company_id="company-1")

    updated = asyncio.run(
        update_inventory_image(
            image.id,
            InventoryImageUpdate(is_primary=True),
            session,
            user,
        )
    )
    assert updated.is_primary
    assert image in session.added

    deleted = asyncio.run(delete_inventory_image(image.id, session, user))
    assert deleted == {"message": "Image deleted successfully"}
    assert image in session.deleted


def test_serve_inventory_image_returns_database_bytes_for_owning_company():
    inventory = SimpleNamespace(id=uuid4(), company_id="company-1")
    image = InventoryImage(
        inventory_id=inventory.id,
        company_id=inventory.company_id,
        image_data=b"image-bytes",
        mime_type="image/png",
    )
    session = _Session(inventory, [image])
    token = jwt.encode(
        {"company_id": inventory.company_id},
        "local-test-secret-only-do-not-use-outside-tests-123456",
        algorithm="HS256",
    )
    request = Request({
        "type": "http",
        "method": "GET",
        "path": "/api/v1/isud/inventory/images/file",
        "headers": [(b"authorization", f"Bearer {token}".encode())],
        "query_string": b"",
    })

    response = asyncio.run(serve_inventory_image_file(image.id, request, session))

    assert response.body == b"image-bytes"
    assert response.media_type == "image/png"


def test_serve_inventory_image_does_not_disclose_other_companies_images():
    inventory = SimpleNamespace(id=uuid4(), company_id="company-1")
    image = InventoryImage(inventory_id=inventory.id, image_data=b"image-bytes")
    session = _Session(inventory, [image])
    token = jwt.encode(
        {"company_id": "company-2"},
        "local-test-secret-only-do-not-use-outside-tests-123456",
        algorithm="HS256",
    )
    request = Request({
        "type": "http",
        "method": "GET",
        "path": "/api/v1/isud/inventory/images/file",
        "headers": [(b"authorization", f"Bearer {token}".encode())],
        "query_string": b"",
    })

    with pytest.raises(HTTPException) as error:
        asyncio.run(serve_inventory_image_file(image.id, request, session))

    assert error.value.status_code == 404
