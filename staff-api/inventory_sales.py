"""Compatibility entry point for point-of-sale inventory consumption."""

from uuid import UUID

from application.sale_inventory_consumption import (
    consume_sale_transaction_inventory as consume_sale_inventory_use_case,
)
from infrastructure.sale_inventory_consumption import (
    SqlModelSaleInventoryConsumptionRepository,
)
from sqlmodel import Session


def consume_sale_transaction_inventory(
    session: Session,
    sale_transaction_id: UUID,
) -> list[dict]:
    """Keep the session-based interface while delegating to the application workflow."""
    repository = SqlModelSaleInventoryConsumptionRepository(session)
    return consume_sale_inventory_use_case(repository, sale_transaction_id)
