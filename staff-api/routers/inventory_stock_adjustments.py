"""HTTP endpoint for audited inventory stock adjustments."""

import logging
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlmodel import select

from database import get_session
from domain.inventory_adjustments import (
    InsufficientStockForAdjustment,
    InvalidStockAdjustmentInput,
    UnsupportedInventoryAdjustment,
    calculate_stock_adjustment_quantities,
    validate_stock_adjustment_input,
)
from inventory_costing import (
    add_inventory_cost_layer,
    consume_inventory_fifo,
    fallback_unit_cost,
)
from models import Inventory, InventoryStockAdjustment, User, UserRole
from routers.auth import get_current_user, get_user_permissions_list

router = APIRouter()
logger = logging.getLogger(__name__)


def _require_stock_adjustment_permission(current_user: User, session: Session) -> None:
    if current_user.role == UserRole.ADMIN:
        return
    permissions = set(get_user_permissions_list(current_user, session))
    if "inventory:write_all" not in permissions and "inventory:admin" not in permissions:
        raise HTTPException(status_code=403, detail="Missing permission: inventory:write_all")


@router.post("/inventory/{inventory_id}/adjustments")
def adjust_inventory_stock(
    inventory_id: UUID,
    payload: dict[str, Any],
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    _require_stock_adjustment_permission(current_user, session)

    try:
        adjustment_input = validate_stock_adjustment_input(
            payload.get("quantity_delta"),
            payload.get("reason"),
            payload.get("unit_cost"),
        )
    except InvalidStockAdjustmentInput as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    quantity_delta = adjustment_input.quantity_delta

    inventory = session.exec(
        select(Inventory)
        .where(
            Inventory.id == inventory_id,
            Inventory.company_id == (current_user.company_id or ""),
        )
        .with_for_update()
    ).first()
    if not inventory:
        raise HTTPException(status_code=404, detail="Inventory item not found.")
    try:
        quantities = calculate_stock_adjustment_quantities(
            inventory.type,
            inventory.quantity,
            quantity_delta,
        )
    except UnsupportedInventoryAdjustment as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except InsufficientStockForAdjustment as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    quantity_before = quantities.quantity_before
    quantity_after = quantities.quantity_after

    adjustment = InventoryStockAdjustment(
        inventory_id=inventory.id,
        user_id=current_user.id,
        quantity_before=quantity_before,
        quantity_delta=quantity_delta,
        quantity_after=quantity_after,
        reason=adjustment_input.reason,
        company_id=current_user.company_id,
    )
    session.add(adjustment)
    try:
        session.flush()
        if quantity_delta > 0:
            unit_cost = adjustment_input.unit_cost
            resolved_unit_cost = unit_cost if unit_cost is not None else fallback_unit_cost(session, inventory)
            add_inventory_cost_layer(
                session,
                inventory,
                quantity_delta,
                resolved_unit_cost,
                "stock_adjustment",
                adjustment.id,
                current_user.company_id,
            )
            inventory.quantity = quantity_after
            adjustment.unit_cost = resolved_unit_cost
            adjustment.extended_cost = (
                resolved_unit_cost * quantity_delta if resolved_unit_cost is not None else None
            )
            session.add(inventory)
            session.add(adjustment)
        else:
            result = consume_inventory_fifo(
                session,
                inventory,
                -quantity_delta,
                "stock_adjustment",
                adjustment.id,
                current_user.company_id,
            )
            adjustment.extended_cost = result["cost_amount"]
            session.add(adjustment)

        session.commit()
    except Exception as exc:
        session.rollback()
        logger.exception("Failed to adjust inventory stock for item %s", inventory_id)
        raise HTTPException(status_code=500, detail=f"Failed to adjust inventory stock: {exc}")

    session.refresh(adjustment)
    return adjustment
