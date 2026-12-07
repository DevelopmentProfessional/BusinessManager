from uuid import uuid4

from application.sale_inventory_consumption import (
    ConsumedInventory,
    consume_sale_transaction_inventory,
)
from domain.sale_inventory_consumption import (
    SaleInventoryItem,
    SaleInventorySnapshot,
)


class FakeSaleInventoryRepository:
    def __init__(self, snapshot):
        self.snapshot = snapshot
        self.consumed = []
        self.feature_deductions = None
        self.marked_sale_id = None

    def load_sale_snapshot(self, sale_id):
        assert sale_id == self.snapshot.sale_id
        return self.snapshot

    def consume_inventory(self, inventory_id, quantity, sale_id, company_id):
        self.consumed.append((inventory_id, quantity, sale_id, company_id))
        return ConsumedInventory(
            inventory_id=inventory_id,
            name="Raw material",
            quantity=1,
            min_stock_level=2,
            quantity_before=3,
        )

    def apply_feature_deductions(self, deductions):
        self.feature_deductions = deductions

    def mark_sale_inventory_consumed(self, sale_id):
        self.marked_sale_id = sale_id


def test_sale_consumption_use_case_applies_plan_and_returns_low_stock_warning():
    sale_id = uuid4()
    inventory_id = uuid4()
    item = SaleInventoryItem(
        id=uuid4(),
        item_type="product",
        item_id=inventory_id,
        quantity=2,
        options_json="[]",
        mix_selections=None,
    )
    snapshot = SaleInventorySnapshot(
        sale_id=sale_id,
        company_id="company-1",
        schedule_id=None,
        items=(item,),
        product_resources={},
        service_resources={},
        bundle_components={},
        schedule_resources_consumed=False,
    )
    repository = FakeSaleInventoryRepository(snapshot)

    warnings = consume_sale_transaction_inventory(repository, sale_id)

    assert repository.consumed == [(inventory_id, 2, sale_id, "company-1")]
    assert warnings == [
        {
            "inventory_id": str(inventory_id),
            "name": "Raw material",
            "quantity": 1,
            "min_stock_level": 2,
        }
    ]
    assert repository.feature_deductions == []
    assert repository.marked_sale_id == sale_id


def test_sale_consumption_use_case_is_noop_when_repository_has_no_sale():
    class EmptyRepository(FakeSaleInventoryRepository):
        def load_sale_snapshot(self, _sale_id):
            return None

    sale_id = uuid4()
    item = SaleInventoryItem(
        id=uuid4(),
        item_type="product",
        item_id=uuid4(),
        quantity=1,
        options_json=None,
        mix_selections=None,
    )
    snapshot = SaleInventorySnapshot(
        sale_id=sale_id,
        company_id="company-1",
        schedule_id=None,
        items=(item,),
        product_resources={},
        service_resources={},
        bundle_components={},
        schedule_resources_consumed=False,
    )
    repository = EmptyRepository(snapshot)

    assert consume_sale_transaction_inventory(repository, sale_id) == []
    assert repository.consumed == []
    assert repository.marked_sale_id is None

