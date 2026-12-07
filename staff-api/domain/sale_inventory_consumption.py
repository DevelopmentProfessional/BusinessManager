"""Pure planning rules for inventory consumed by sale line items."""

import json
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Sequence
from uuid import UUID


@dataclass(frozen=True)
class SaleInventoryItem:
    id: UUID
    item_type: Optional[str]
    item_id: Optional[UUID]
    quantity: Optional[int]
    options_json: Optional[str]
    mix_selections: Optional[str]


@dataclass(frozen=True)
class ProductResourceUsage:
    resource_id: Optional[UUID]
    quantity_per_batch: Optional[float]


@dataclass(frozen=True)
class ServiceResourceUsage:
    inventory_id: Optional[UUID]
    quantity: Optional[float]
    consumption_rate_pct: Optional[float]


@dataclass(frozen=True)
class BundleComponentUsage:
    component_id: UUID
    quantity: Optional[float]
    is_product: bool


@dataclass(frozen=True)
class SaleInventorySnapshot:
    sale_id: UUID
    company_id: Optional[str]
    schedule_id: Optional[UUID]
    items: Sequence[SaleInventoryItem]
    product_resources: Mapping[UUID, Sequence[ProductResourceUsage]]
    service_resources: Mapping[UUID, Sequence[ServiceResourceUsage]]
    bundle_components: Mapping[UUID, Sequence[BundleComponentUsage]]
    schedule_resources_consumed: bool


@dataclass(frozen=True)
class FeatureStockDeduction:
    inventory_id: UUID
    options: list[Any]
    quantity: int


@dataclass(frozen=True)
class SaleInventoryPlan:
    deductions: Mapping[UUID, float]
    feature_deductions: Sequence[FeatureStockDeduction]
    malformed_mix_item_ids: Sequence[UUID]


def product_resource_ids(items: Sequence[SaleInventoryItem]) -> set[UUID]:
    """Find products whose linked resources may be consumed by these sale items."""
    product_ids: set[UUID] = set()
    for item in items:
        if item.item_type == "product" and item.item_id:
            product_ids.add(item.item_id)
        elif item.item_type == "mix" and item.mix_selections:
            try:
                selections = json.loads(item.mix_selections)
            except (TypeError, ValueError):
                continue
            if isinstance(selections, list):
                for selection in selections:
                    product_id = selection.get("product_id") if isinstance(selection, dict) else None
                    if product_id:
                        try:
                            product_ids.add(UUID(str(product_id)))
                        except (TypeError, ValueError):
                            continue
        elif item.item_type == "service":
            try:
                options = json.loads(item.options_json or "[]")
            except (TypeError, ValueError):
                continue
            if isinstance(options, list):
                for addon in options:
                    if (
                        isinstance(addon, dict)
                        and addon.get("consume_inventory")
                        and addon.get("linked_product_id")
                    ):
                        product_ids.add(UUID(str(addon["linked_product_id"])))
    return product_ids


def service_resource_ids(items: Sequence[SaleInventoryItem]) -> set[UUID]:
    return {
        item.item_id
        for item in items
        if item.item_type == "service" and item.item_id is not None
    }


def bundle_ids(items: Sequence[SaleInventoryItem]) -> set[UUID]:
    return {
        item.item_id
        for item in items
        if item.item_type == "bundle" and item.item_id is not None
    }


def _parsed_options(options_json: Optional[str]) -> list[Any]:
    try:
        options = json.loads(options_json or "[]")
    except (TypeError, ValueError):
        return []
    return options if isinstance(options, list) else []


def plan_sale_inventory_consumption(snapshot: SaleInventorySnapshot) -> SaleInventoryPlan:
    deductions: dict[UUID, float] = {}
    feature_deductions: list[FeatureStockDeduction] = []
    malformed_mix_item_ids: list[UUID] = []

    def add_deduction(inventory_id: Any, quantity: float) -> None:
        if not inventory_id or quantity <= 0:
            return
        inventory_uuid = UUID(str(inventory_id))
        deductions[inventory_uuid] = deductions.get(inventory_uuid, 0.0) + float(quantity)

    def add_product_resources(product_id: UUID, units_sold: float) -> None:
        for resource_link in snapshot.product_resources.get(product_id, ()):
            add_deduction(
                resource_link.resource_id,
                float(resource_link.quantity_per_batch or 0) * units_sold,
            )

    def add_service_resources(service_id: UUID, units_sold: float) -> None:
        for resource_link in snapshot.service_resources.get(service_id, ()):
            rate = (
                float(resource_link.consumption_rate_pct) / 100
                if resource_link.consumption_rate_pct is not None
                else 1.0
            )
            add_deduction(
                resource_link.inventory_id,
                float(resource_link.quantity or 0) * rate * units_sold,
            )

    for item in snapshot.items:
        item_type = item.item_type
        item_id = item.item_id
        quantity_sold = int(item.quantity or 1)

        if item_type == "product" and item_id:
            add_deduction(item_id, quantity_sold)
            add_product_resources(item_id, quantity_sold)
            options = _parsed_options(item.options_json)
            if options:
                feature_deductions.append(
                    FeatureStockDeduction(item_id, options, quantity_sold)
                )

        elif item_type == "mix" and item_id:
            try:
                selections = json.loads(item.mix_selections) if item.mix_selections else []
                for selection in selections:
                    product_id = selection.get("product_id")
                    quantity = int(selection.get("quantity", 0) or 0) * quantity_sold
                    add_deduction(product_id, quantity)
                    if product_id and quantity > 0:
                        add_product_resources(UUID(str(product_id)), quantity)
            except (TypeError, ValueError, AttributeError):
                malformed_mix_item_ids.append(item.id)

        elif item_type == "bundle" and item_id:
            for component in snapshot.bundle_components.get(item_id, ()):
                if component.is_product:
                    units = int(float(component.quantity or 0) * quantity_sold)
                    add_deduction(component.component_id, units)
                    add_product_resources(component.component_id, units)

        elif item_type == "service":
            if item_id and not snapshot.schedule_resources_consumed:
                add_service_resources(item_id, quantity_sold)
            for addon in _parsed_options(item.options_json):
                if not isinstance(addon, dict) or not addon.get("consume_inventory"):
                    continue
                inventory_id = addon.get("linked_inventory_id")
                product_id = addon.get("linked_product_id")
                consume_per_unit = float(addon.get("consume_quantity_per_unit") or 0)
                addon_quantity = float(addon.get("quantity") or 0)
                units_to_consume = consume_per_unit * addon_quantity * quantity_sold
                for linked_inventory_id in {inventory_id, product_id} - {None, ""}:
                    add_deduction(linked_inventory_id, units_to_consume)
                if product_id:
                    add_product_resources(UUID(str(product_id)), units_to_consume)

    return SaleInventoryPlan(
        deductions=deductions,
        feature_deductions=feature_deductions,
        malformed_mix_item_ids=malformed_mix_item_ids,
    )
