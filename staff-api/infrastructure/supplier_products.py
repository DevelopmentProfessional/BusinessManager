"""SQLModel persistence adapter for inventory supplier-product links."""

from uuid import UUID

from sqlmodel import Session, select

from models import Inventory, Supplier, SupplierProduct


class SqlModelInventorySupplierRepository:
    def __init__(self, session: Session):
        self._session = session

    def supplier_belongs_to_company(self, supplier_id: UUID, company_id: str) -> bool:
        supplier = self._session.get(Supplier, supplier_id)
        return bool(supplier and supplier.company_id == company_id)

    def set_preferred_supplier_product(
        self,
        inventory: Inventory,
        supplier_id: UUID,
        company_id: str,
    ) -> None:
        product = self._session.exec(
            select(SupplierProduct).where(
                SupplierProduct.supplier_id == supplier_id,
                SupplierProduct.inventory_id == inventory.id,
                SupplierProduct.company_id == company_id,
            )
        ).first()
        if product is None:
            product = SupplierProduct(
                supplier_id=supplier_id,
                inventory_id=inventory.id,
                company_id=company_id,
            )

        product.is_preferred = True
        inventory.supplier_id = supplier_id

        other_products = self._session.exec(
            select(SupplierProduct).where(
                SupplierProduct.inventory_id == inventory.id,
                SupplierProduct.company_id == company_id,
                SupplierProduct.id != product.id,
            )
        ).all()
        for other_product in other_products:
            other_product.is_preferred = False
            self._session.add(other_product)
        self._session.add(product)
