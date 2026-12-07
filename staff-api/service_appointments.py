"""Inventory and physical-asset execution for scheduled services."""

import logging
from collections import defaultdict
from datetime import datetime, timedelta
from uuid import UUID

from fastapi import HTTPException
from sqlmodel import Session, select

from inventory_costing import consume_inventory_fifo
from models import (
    AssetUnit,
    Inventory,
    InventoryCostConsumption,
    SaleTransaction,
    Schedule,
    ServiceAsset,
    ServiceResource,
)

logger = logging.getLogger(__name__)
ACTIVE_ASSET_STATUSES = {"scheduled", "confirmed"}


def _asset_end(schedule: Schedule, requirement: ServiceAsset):
    duration = requirement.asset_duration_minutes or schedule.duration_minutes or 60
    return schedule.appointment_date + timedelta(minutes=float(duration))


def _overlaps(start, end, other_start, other_end) -> bool:
    return start < other_end and end > other_start


def release_schedule_assets(session: Session, schedule_id: UUID) -> None:
    units = session.exec(
        select(AssetUnit).where(AssetUnit.schedule_id == schedule_id)
    ).all()
    for unit in units:
        unit.schedule_id = None
        if unit.state == "in_use":
            unit.state = "available"
        session.add(unit)


def reserve_schedule_assets(session: Session, schedule: Schedule, company_id: str) -> None:
    """Reserve distinct physical units for each active service asset requirement."""
    if (
        str(schedule.status or "").lower() not in ACTIVE_ASSET_STATUSES
        or str(schedule.task_type or "service").lower() != "service"
        or not schedule.service_id
    ):
        release_schedule_assets(session, schedule.id)
        return

    requirements = session.exec(
        select(ServiceAsset).where(
            ServiceAsset.service_id == schedule.service_id,
            ServiceAsset.company_id == company_id,
        )
    ).all()
    if not requirements:
        release_schedule_assets(session, schedule.id)
        return

    by_inventory = defaultdict(list)
    for requirement in requirements:
        by_inventory[requirement.inventory_id].append(requirement)

    active_schedules = session.exec(
        select(Schedule).where(
            Schedule.company_id == company_id,
            Schedule.status.in_(ACTIVE_ASSET_STATUSES),
            Schedule.id != schedule.id,
        )
    ).all()
    selected_units = []

    for inventory_id, needed in sorted(by_inventory.items(), key=lambda item: str(item[0])):
        units = session.exec(
            select(AssetUnit)
            .where(
                AssetUnit.inventory_id == inventory_id,
                AssetUnit.company_id == company_id,
            )
            .order_by(AssetUnit.created_at, AssetUnit.id)
            .with_for_update()
        ).all()
        if not units:
            # Keep legacy services bookable when no physical-unit records exist.
            continue

        relevant_requirements = session.exec(
            select(ServiceAsset).where(
                ServiceAsset.inventory_id == inventory_id,
                ServiceAsset.company_id == company_id,
            )
        ).all()
        requirements_by_service = defaultdict(list)
        for requirement in relevant_requirements:
            requirements_by_service[requirement.service_id].append(requirement)

        blocked_schedule_ids = set()
        unassigned_overlap_count = 0
        for other in active_schedules:
            other_requirements = requirements_by_service.get(other.service_id, [])
            overlapping_requirements = [
                requirement
                for requirement in other_requirements
                if _overlaps(
                    schedule.appointment_date,
                    max(_asset_end(schedule, item) for item in needed),
                    other.appointment_date,
                    _asset_end(other, requirement),
                )
            ]
            if not overlapping_requirements:
                continue
            blocked_schedule_ids.add(other.id)
            assigned_count = sum(1 for unit in units if unit.schedule_id == other.id)
            unassigned_overlap_count += max(0, len(overlapping_requirements) - assigned_count)

        candidates = [
            unit
            for unit in units
            if unit.state not in {"maintenance", "arriving_soon"}
            and not (unit.state == "in_use" and unit.schedule_id is None)
            and unit.schedule_id not in blocked_schedule_ids
        ]
        candidates.sort(
            key=lambda unit: (
                unit.schedule_id != schedule.id,
                unit.created_at or datetime.min,
                str(unit.id),
            )
        )
        if len(candidates) < len(needed) + unassigned_overlap_count:
            raise HTTPException(
                status_code=409,
                detail="Required service equipment is unavailable for this appointment time.",
            )
        selected_units.extend(candidates[unassigned_overlap_count : unassigned_overlap_count + len(needed)])

    selected_ids = {unit.id for unit in selected_units}
    existing_reservations = session.exec(
        select(AssetUnit).where(AssetUnit.schedule_id == schedule.id)
    ).all()
    for unit in existing_reservations:
        if unit.id not in selected_ids:
            unit.schedule_id = None
            if unit.state == "in_use":
                unit.state = "available"
            session.add(unit)
    for unit in selected_units:
        unit.schedule_id = schedule.id
        unit.state = "in_use"
        session.add(unit)


def consume_schedule_service_resources(session: Session, schedule: Schedule, company_id: str) -> list[dict]:
    """Consume service resources once when an appointment is completed."""
    if not schedule.service_id or str(schedule.task_type or "service").lower() != "service":
        return []

    already_consumed = session.exec(
        select(InventoryCostConsumption.id).where(
            InventoryCostConsumption.reference_type == "service_schedule",
            InventoryCostConsumption.reference_id == schedule.id,
            InventoryCostConsumption.company_id == company_id,
        )
    ).first()
    if already_consumed:
        return []

    linked_sale = session.exec(
        select(SaleTransaction).where(
            SaleTransaction.schedule_id == schedule.id,
            SaleTransaction.company_id == company_id,
        )
    ).first()
    if linked_sale and linked_sale.inventory_consumed_at:
        return []

    resources = session.exec(
        select(ServiceResource).where(
            ServiceResource.service_id == schedule.service_id,
            ServiceResource.company_id == company_id,
        )
    ).all()
    deductions = defaultdict(float)
    for resource in resources:
        rate = (
            float(resource.consumption_rate_pct) / 100
            if resource.consumption_rate_pct is not None
            else 1.0
        )
        deductions[resource.inventory_id] += float(resource.quantity or 0) * rate

    warnings = []
    for inventory_id, quantity in deductions.items():
        if quantity <= 0:
            continue
        inventory = session.get(Inventory, inventory_id)
        if not inventory or inventory.company_id != company_id:
            raise HTTPException(
                status_code=409,
                detail="A service consumable is no longer available in this company inventory.",
            )
        consume_inventory_fifo(
            session,
            inventory,
            quantity,
            "service_schedule",
            schedule.id,
            company_id,
        )
        if inventory.min_stock_level is not None and inventory.quantity <= inventory.min_stock_level:
            warning = {
                "inventory_id": str(inventory.id),
                "name": inventory.name,
                "quantity": inventory.quantity,
                "min_stock_level": inventory.min_stock_level,
            }
            warnings.append(warning)
            logger.warning(
                "Service completion left inventory below its minimum stock level",
                extra={
                    "company_id": company_id,
                    "inventory_id": warning["inventory_id"],
                    "inventory_name": warning["name"],
                    "quantity": warning["quantity"],
                    "min_stock_level": warning["min_stock_level"],
                },
            )
    return warnings
