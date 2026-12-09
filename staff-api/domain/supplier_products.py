"""Pure validation for supplier-product links on inventory records."""

from dataclasses import dataclass
from uuid import UUID


class InvalidSupplierProductInput(ValueError):
    """Supplier-product input that cannot be accepted."""


@dataclass(frozen=True)
class SupplierProductInput:
    supplier_id: UUID


def validate_supplier_product_input(
    data: object, preferred_supplier_id: object
) -> SupplierProductInput:
    if not isinstance(data, dict):
        raise InvalidSupplierProductInput("Supplier product details must be an object")

    try:
        supplier_id = UUID(str(data.get("supplier_id")))
    except (TypeError, ValueError) as exc:
        raise InvalidSupplierProductInput("A valid supplier is required") from exc

    try:
        inventory_supplier_id = UUID(str(preferred_supplier_id))
    except (TypeError, ValueError) as exc:
        raise InvalidSupplierProductInput(
            "Inventory item must have a valid preferred supplier"
        ) from exc
    if supplier_id != inventory_supplier_id:
        raise InvalidSupplierProductInput(
            "Supplier product must match the item's preferred supplier"
        )

    return SupplierProductInput(supplier_id=supplier_id)
