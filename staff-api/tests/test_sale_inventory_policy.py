import json
from uuid import uuid4

from domain.sale_inventory_consumption import (
    BundleComponentUsage,
    ProductResourceUsage,
    SaleInventoryItem,
    SaleInventorySnapshot,
    ServiceResourceUsage,
    plan_sale_inventory_consumption,
    product_resource_ids,
)


def test_product_sale_plans_item_resource_and_feature_deductions():
    sale_item_id = uuid4()
    product_id = uuid4()
    resource_id = uuid4()
    option_id = uuid4()
    item = SaleInventoryItem(
        id=sale_item_id,
        item_type="product",
        item_id=product_id,
        quantity=2,
        options_json=json.dumps([{"optionId": str(option_id)}]),
        mix_selections=None,
    )
    snapshot = SaleInventorySnapshot(
        sale_id=uuid4(),
        company_id="company-1",
        schedule_id=None,
        items=(item,),
        product_resources={
            product_id: (ProductResourceUsage(resource_id, 0.5),),
        },
        service_resources={},
        bundle_components={},
        schedule_resources_consumed=False,
    )

    plan = plan_sale_inventory_consumption(snapshot)

    assert plan.deductions == {product_id: 2, resource_id: 1}
    assert len(plan.feature_deductions) == 1
    assert plan.feature_deductions[0].inventory_id == product_id
    assert plan.feature_deductions[0].options == [{"optionId": str(option_id)}]
    assert plan.malformed_mix_item_ids == []


def test_mix_bundle_and_scheduled_service_rules_are_planned():
    mix_product_id, bundle_id, bundle_product_id = uuid4(), uuid4(), uuid4()
    service_id, service_resource_id = uuid4(), uuid4()
    material_id, addon_product_id = uuid4(), uuid4()
    mix_item = SaleInventoryItem(
        id=uuid4(),
        item_type="mix",
        item_id=uuid4(),
        quantity=2,
        options_json=None,
        mix_selections=json.dumps(
            [{"product_id": str(mix_product_id), "quantity": 3}]
        ),
    )
    bundle_item = SaleInventoryItem(
        id=uuid4(),
        item_type="bundle",
        item_id=bundle_id,
        quantity=2,
        options_json=None,
        mix_selections=None,
    )
    service_item = SaleInventoryItem(
        id=uuid4(),
        item_type="service",
        item_id=service_id,
        quantity=2,
        options_json=json.dumps(
            [
                {
                    "consume_inventory": True,
                    "linked_inventory_id": str(material_id),
                    "linked_product_id": str(addon_product_id),
                    "consume_quantity_per_unit": 0.5,
                    "quantity": 2,
                }
            ]
        ),
        mix_selections=None,
    )
    snapshot = SaleInventorySnapshot(
        sale_id=uuid4(),
        company_id="company-1",
        schedule_id=uuid4(),
        items=(mix_item, bundle_item, service_item),
        product_resources={
            mix_product_id: (ProductResourceUsage(service_resource_id, 0.5),),
            bundle_product_id: (ProductResourceUsage(service_resource_id, 1),),
            addon_product_id: (ProductResourceUsage(material_id, 1),),
        },
        service_resources={
            service_id: (ServiceResourceUsage(service_resource_id, 10, None),),
        },
        bundle_components={
            bundle_id: (BundleComponentUsage(bundle_product_id, 1.5, True),),
        },
        schedule_resources_consumed=True,
    )

    plan = plan_sale_inventory_consumption(snapshot)

    assert plan.deductions == {
        mix_product_id: 6,
        service_resource_id: 3 + 3,
        bundle_product_id: 3,
        material_id: 2 + 2,
        addon_product_id: 2,
    }


def test_malformed_mix_selection_is_reported_without_aborting_plan():
    item = SaleInventoryItem(
        id=uuid4(),
        item_type="mix",
        item_id=uuid4(),
        quantity=1,
        options_json=None,
        mix_selections="not-json",
    )
    snapshot = SaleInventorySnapshot(
        sale_id=uuid4(),
        company_id="company-1",
        schedule_id=None,
        items=(item,),
        product_resources={},
        service_resources={},
        bundle_components={},
        schedule_resources_consumed=False,
    )

    plan = plan_sale_inventory_consumption(snapshot)

    assert plan.deductions == {}
    assert plan.malformed_mix_item_ids == [item.id]


def test_invalid_mix_product_id_is_reported_without_aborting_snapshot_loading():
    item = SaleInventoryItem(
        id=uuid4(),
        item_type="mix",
        item_id=uuid4(),
        quantity=1,
        options_json=None,
        mix_selections=json.dumps(
            [{"product_id": "not-a-uuid", "quantity": 1}]
        ),
    )
    snapshot = SaleInventorySnapshot(
        sale_id=uuid4(),
        company_id="company-1",
        schedule_id=None,
        items=(item,),
        product_resources={},
        service_resources={},
        bundle_components={},
        schedule_resources_consumed=False,
    )

    assert product_resource_ids((item,)) == set()
    plan = plan_sale_inventory_consumption(snapshot)
    assert plan.deductions == {}
    assert plan.malformed_mix_item_ids == [item.id]


def test_product_resource_id_collection_includes_mix_and_service_addons():
    product_id, addon_product_id = uuid4(), uuid4()
    items = (
        SaleInventoryItem(
            id=uuid4(),
            item_type="mix",
            item_id=uuid4(),
            quantity=1,
            options_json=None,
            mix_selections=json.dumps([{"product_id": str(product_id)}]),
        ),
        SaleInventoryItem(
            id=uuid4(),
            item_type="service",
            item_id=uuid4(),
            quantity=1,
            options_json=json.dumps(
                [{"consume_inventory": True, "linked_product_id": str(addon_product_id)}]
            ),
            mix_selections=None,
        ),
    )

    assert product_resource_ids(items) == {product_id, addon_product_id}

