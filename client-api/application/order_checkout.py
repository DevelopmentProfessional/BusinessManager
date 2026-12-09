"""Application workflow for resolving client checkout items from the catalog."""

import logging
from typing import Optional, Protocol
from uuid import UUID

logger = logging.getLogger(__name__)


class InvalidCheckoutItem(Exception):
    """Checkout item input is not supported or valid."""


class CheckoutItemUnavailable(Exception):
    """The requested item is not available to the client's company."""


class CheckoutCatalogRepository(Protocol):
    def product(self, item_id: UUID, company_id: Optional[str]) -> object | None:
        """Return a company-scoped inventory product."""

    def service(self, item_id: UUID, company_id: Optional[str]) -> object | None:
        """Return a company-scoped service."""


def parse_optional_uuid(value: str | UUID | None, field_name: str, item_name: str) -> UUID | None:
    if value in (None, ""):
        return None
    if isinstance(value, UUID):
        return value
    try:
        return UUID(str(value))
    except (TypeError, ValueError):
        logger.warning(
            "Checkout received invalid %s for item '%s': %r",
            field_name,
            item_name,
            value,
        )
        return None


def resolve_checkout_item(
    repository: CheckoutCatalogRepository,
    item: object,
    company_id: Optional[str],
) -> dict:
    item_type = (getattr(item, "item_type", None) or "").strip().lower()
    parsed_item_id = parse_optional_uuid(
        getattr(item, "item_id", None),
        "item_id",
        getattr(item, "item_name", ""),
    )
    if not parsed_item_id:
        raise InvalidCheckoutItem(f"Invalid {item_type or 'order'} item.")

    if item_type == "product":
        catalog_item = repository.product(parsed_item_id, company_id)
    elif item_type == "service":
        catalog_item = repository.service(parsed_item_id, company_id)
    else:
        raise InvalidCheckoutItem("Unsupported order item type.")

    if not catalog_item:
        raise CheckoutItemUnavailable("Order item is not available.")

    quantity = int(item.quantity)
    if quantity <= 0 or quantity > 100:
        raise InvalidCheckoutItem("Item quantity must be between 1 and 100.")

    item_name = getattr(catalog_item, "name", None)
    return {
        "item_id": parsed_item_id,
        "item_type": item_type,
        "item_name": item_name,
        "unit_price": float(getattr(catalog_item, "price", None) or 0),
        "quantity": quantity,
        "booking_id": parse_optional_uuid(
            getattr(item, "booking_id", None),
            "booking_id",
            item_name or "",
        ),
        "options_json": getattr(item, "options_json", None),
    }
