"""SQLModel repository for sale inventory consumption."""

import json
from datetime import datetime
from typing import Optional, Sequence
from uuid import UUID

from sqlmodel import Session, select

from application.sale_inventory_consumption import ConsumedInventory
from domain.sale_inventory_consumption import (
    BundleComponentUsage,
    FeatureStockDeduction,
    ProductResourceUsage,
    SaleInventoryItem,
    SaleInventorySnapshot,
    ServiceResourceUsage,
    bundle_ids,
    product_resource_ids,
    service_resource_ids,
)
from inventory_costing import consume_inventory_fifo
from models import (
    BundleComponent,
    Inventory,
    InventoryCostConsumption,
    InventoryFeatureCombination,
    InventoryFeatureOptionData,
    ProductResource,
    SaleTransaction,
    SaleTransactionItem,
    ServiceResource,
)


class SqlModelSaleInventoryConsumptionRepository:
    def __init__(self, session: Session):
        self._session = session
        self._sale: Optional[SaleTransaction] = None

    def load_sale_snapshot(self, sale_id: UUID) -> Optional[SaleInventorySnapshot]:
        sale = self._session.get(SaleTransaction, sale_id)
        if not sale or getattr(sale, "inventory_consumed_at", None):
            return None
        self._sale = sale

        sale_items = self._session.exec(
            select(SaleTransactionItem).where(SaleTransactionItem.sale_transaction_id == sale_id)
        ).all()
        items = tuple(
            SaleInventoryItem(
                id=item.id,
                item_type=getattr(item, "item_type", None),
                item_id=getattr(item, "item_id", None),
                quantity=getattr(item, "quantity", 1),
                options_json=getattr(item, "options_json", None),
                mix_selections=getattr(item, "mix_selections", None),
            )
            for item in sale_items
        )

        all_bundle_ids = bundle_ids(items)
        components_by_bundle: dict[UUID, list[BundleComponent]] = {}
        component_ids: set[UUID] = set()
        if all_bundle_ids:
            components = self._session.exec(
                select(BundleComponent).where(BundleComponent.bundle_id.in_(all_bundle_ids))
            ).all()
            for component in components:
                components_by_bundle.setdefault(component.bundle_id, []).append(component)
                component_ids.add(component.component_id)

        component_inventories = {}
        if component_ids:
            component_inventories = {
                inventory.id: inventory
                for inventory in self._session.exec(
                    select(Inventory).where(Inventory.id.in_(component_ids))
                ).all()
            }

        service_ids = service_resource_ids(items)
        service_resources: dict[UUID, list[ServiceResourceUsage]] = {}
        if service_ids:
            rows = self._session.exec(
                select(ServiceResource).where(
                    ServiceResource.service_id.in_(service_ids),
                    ServiceResource.company_id == sale.company_id,
                )
            ).all()
            for row in rows:
                service_id = row.service_id
                service_resources.setdefault(service_id, []).append(
                    ServiceResourceUsage(
                        inventory_id=row.inventory_id,
                        quantity=row.quantity,
                        consumption_rate_pct=row.consumption_rate_pct,
                    )
                )

        schedule_resources_consumed = False
        schedule_id = getattr(sale, "schedule_id", None)
        if schedule_id and service_ids:
            schedule_resources_consumed = (
                self._session.exec(
                    select(InventoryCostConsumption.id).where(
                        InventoryCostConsumption.reference_type == "service_schedule",
                        InventoryCostConsumption.reference_id == schedule_id,
                        InventoryCostConsumption.company_id == sale.company_id,
                    )
                ).first()
                is not None
            )

        all_product_ids = product_resource_ids(items)
        bundle_components: dict[UUID, list[BundleComponentUsage]] = {}
        for bundle_id, components in components_by_bundle.items():
            for component in components:
                inventory = component_inventories.get(component.component_id)
                is_product = inventory is not None and (inventory.type or "").lower() == "product"
                bundle_components.setdefault(bundle_id, []).append(
                    BundleComponentUsage(
                        component_id=component.component_id,
                        quantity=component.quantity,
                        is_product=is_product,
                    )
                )
                if is_product:
                    all_product_ids.add(component.component_id)

        product_resources: dict[UUID, list[ProductResourceUsage]] = {}
        if all_product_ids:
            rows = self._session.exec(
                select(ProductResource).where(
                    ProductResource.inventory_id.in_(all_product_ids),
                    ProductResource.company_id == sale.company_id,
                )
            ).all()
            for row in rows:
                product_resources.setdefault(row.inventory_id, []).append(
                    ProductResourceUsage(
                        resource_id=row.resource_id,
                        quantity_per_batch=row.quantity_per_batch,
                    )
                )

        return SaleInventorySnapshot(
            sale_id=sale.id,
            company_id=sale.company_id,
            schedule_id=schedule_id,
            items=items,
            product_resources=product_resources,
            service_resources=service_resources,
            bundle_components=bundle_components,
            schedule_resources_consumed=schedule_resources_consumed,
        )

    def consume_inventory(
        self,
        inventory_id: UUID,
        quantity: float,
        sale_id: UUID,
        company_id: Optional[str],
    ) -> Optional[ConsumedInventory]:
        inventory = self._session.get(Inventory, inventory_id)
        if inventory is None:
            return None

        quantity_before = float(getattr(inventory, "quantity", 0) or 0)
        consume_inventory_fifo(
            self._session,
            inventory,
            quantity,
            "sale",
            sale_id,
            company_id,
        )
        return ConsumedInventory(
            inventory_id=inventory.id,
            name=getattr(inventory, "name", None),
            quantity=float(getattr(inventory, "quantity", 0) or 0),
            min_stock_level=getattr(inventory, "min_stock_level", None),
            quantity_before=quantity_before,
        )

    def apply_feature_deductions(
        self,
        deductions: Sequence[FeatureStockDeduction],
    ) -> None:
        for deduction in deductions:
            combination_key = "|".join(
                sorted(
                    str(option.get("optionId") or option.get("option_id"))
                    for option in deduction.options
                    if isinstance(option, dict)
                    and (option.get("optionId") or option.get("option_id"))
                )
            )
            combination = (
                self._session.exec(
                    select(InventoryFeatureCombination).where(
                        InventoryFeatureCombination.inventory_id == deduction.inventory_id,
                        InventoryFeatureCombination.combination_key == combination_key,
                    )
                ).first()
                if combination_key
                else None
            )
            if combination is not None:
                combination.quantity = max(0, combination.quantity - deduction.quantity)
                self._session.add(combination)
                combinations = self._session.exec(
                    select(InventoryFeatureCombination).where(
                        InventoryFeatureCombination.inventory_id == deduction.inventory_id
                    )
                ).all()
                totals: dict[UUID, int] = {}
                for row in combinations:
                    try:
                        option_ids = json.loads(row.option_ids_json or "[]")
                    except (TypeError, ValueError):
                        option_ids = []
                    for option_id in option_ids:
                        option_uuid = UUID(str(option_id))
                        totals[option_uuid] = totals.get(option_uuid, 0) + row.quantity
                option_rows = self._session.exec(
                    select(InventoryFeatureOptionData).where(
                        InventoryFeatureOptionData.inventory_id == deduction.inventory_id
                    )
                ).all()
                for row in option_rows:
                    row.quantity = totals.get(row.option_id, 0)
                    self._session.add(row)
            else:
                for option in deduction.options:
                    if not isinstance(option, dict):
                        continue
                    option_id = option.get("optionId") or option.get("option_id")
                    feature_id = option.get("featureId") or option.get("feature_id")
                    if not option_id or not feature_id:
                        continue
                    option_row = self._session.exec(
                        select(InventoryFeatureOptionData).where(
                            InventoryFeatureOptionData.inventory_id == deduction.inventory_id,
                            InventoryFeatureOptionData.feature_id == UUID(str(feature_id)),
                            InventoryFeatureOptionData.option_id == UUID(str(option_id)),
                        )
                    ).first()
                    if option_row is not None:
                        option_row.quantity = max(0, option_row.quantity - deduction.quantity)
                        self._session.add(option_row)

    def mark_sale_inventory_consumed(self, sale_id: UUID) -> None:
        sale = self._sale if self._sale and self._sale.id == sale_id else None
        if sale is None:
            return
        sale.inventory_consumed_at = datetime.utcnow()
        self._session.add(sale)
