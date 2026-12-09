from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

from application.supplier_products import SupplierNotFound, save_inventory_supplier_product
from domain.supplier_products import (
    InvalidSupplierProductInput,
    validate_supplier_product_input,
)
from infrastructure.supplier_products import SqlModelInventorySupplierRepository
from models import Inventory, SupplierProduct


class FakeSupplierRepository:
    def __init__(self, supplier_is_valid=True):
        self.supplier_is_valid = supplier_is_valid
        self.saved = []

    def supplier_belongs_to_company(self, _supplier_id, _company_id):
        return self.supplier_is_valid

    def set_preferred_supplier_product(self, inventory, supplier_id, company_id):
        self.saved.append((inventory, supplier_id, company_id))


class FakeResult:
    def __init__(self, first=None, rows=None):
        self.first_value = first
        self.rows = rows or []

    def first(self):
        return self.first_value

    def all(self):
        return self.rows


class FakeSession:
    def __init__(self, supplier=None, results=()):
        self.supplier = supplier
        self.results = list(results)
        self.added = []

    def get(self, _model, _record_id):
        return self.supplier

    def exec(self, _statement):
        return self.results.pop(0)

    def add(self, record):
        self.added.append(record)


def test_supplier_product_input_requires_matching_valid_preferred_supplier():
    supplier_id = uuid4()

    assert validate_supplier_product_input(
        {"supplier_id": str(supplier_id)},
        supplier_id,
    ).supplier_id == supplier_id

    with pytest.raises(InvalidSupplierProductInput, match="A valid supplier is required"):
        validate_supplier_product_input({"supplier_id": "invalid"}, supplier_id)
    with pytest.raises(InvalidSupplierProductInput, match="valid preferred supplier"):
        validate_supplier_product_input({"supplier_id": str(supplier_id)}, None)
    with pytest.raises(InvalidSupplierProductInput, match="must match"):
        validate_supplier_product_input({"supplier_id": str(uuid4())}, supplier_id)


def test_application_rejects_supplier_outside_company_before_persistence():
    supplier_id = uuid4()
    inventory = SimpleNamespace(supplier_id=supplier_id)
    repository = FakeSupplierRepository(supplier_is_valid=False)

    with pytest.raises(SupplierNotFound, match="Supplier not found"):
        save_inventory_supplier_product(
            repository,
            inventory,
            {"supplier_id": str(supplier_id)},
            "company-a",
        )

    assert repository.saved == []


def test_sqlmodel_repository_marks_selected_supplier_product_preferred():
    supplier_id = uuid4()
    inventory_id = uuid4()
    company_id = "company-a"
    inventory = Inventory(id=inventory_id, name="Camera", supplier_id=supplier_id)
    existing_product = SupplierProduct(
        supplier_id=supplier_id,
        inventory_id=inventory_id,
        company_id=company_id,
        is_preferred=False,
    )
    other_product = SupplierProduct(
        supplier_id=uuid4(),
        inventory_id=inventory_id,
        company_id=company_id,
        is_preferred=True,
    )
    session = FakeSession(
        supplier=SimpleNamespace(company_id=company_id),
        results=[FakeResult(first=existing_product), FakeResult(rows=[other_product])],
    )
    repository = SqlModelInventorySupplierRepository(session)

    save_inventory_supplier_product(
        repository,
        inventory,
        {"supplier_id": str(supplier_id)},
        company_id,
    )

    assert existing_product.is_preferred is True
    assert other_product.is_preferred is False
    assert inventory.supplier_id == supplier_id
    assert session.added == [other_product, existing_product]


def test_isud_supplier_product_helper_preserves_http_error_contract():
    from routers import isud

    inventory = Inventory(id=uuid4(), name="Camera", supplier_id=uuid4())
    with pytest.raises(HTTPException) as invalid_input:
        isud._save_inventory_supplier_product(FakeSession(), inventory, "invalid", "company-a")
    assert invalid_input.value.status_code == 400
    assert invalid_input.value.detail == "Supplier product details must be an object"

    with pytest.raises(HTTPException) as missing_supplier:
        isud._save_inventory_supplier_product(
            FakeSession(supplier=None),
            inventory,
            {"supplier_id": str(inventory.supplier_id)},
            "company-a",
        )
    assert missing_supplier.value.status_code == 404
    assert missing_supplier.value.detail == "Supplier not found"
