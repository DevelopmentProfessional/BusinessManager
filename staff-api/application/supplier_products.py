"""Application workflow for linking a supplier product to inventory."""

from typing import Protocol
from uuid import UUID

from domain.supplier_products import validate_supplier_product_input


class InventorySupplierRepository(Protocol):
    def supplier_belongs_to_company(self, supplier_id: UUID, company_id: str) -> bool:
        """Check supplier ownership for the current company."""

    def set_preferred_supplier_product(
        self,
        inventory: object,
        supplier_id: UUID,
        company_id: str,
    ) -> None:
        """Persist the preferred supplier-product link without committing."""


class SupplierNotFound(Exception):
    """The selected supplier is not available in the inventory company."""


def save_inventory_supplier_product(
    repository: InventorySupplierRepository,
    inventory: object,
    data: object,
    company_id: str,
) -> None:
    supplier_product = validate_supplier_product_input(
        data, getattr(inventory, "supplier_id", None)
    )
    if not repository.supplier_belongs_to_company(supplier_product.supplier_id, company_id):
        raise SupplierNotFound("Supplier not found")
    repository.set_preferred_supplier_product(inventory, supplier_product.supplier_id, company_id)
