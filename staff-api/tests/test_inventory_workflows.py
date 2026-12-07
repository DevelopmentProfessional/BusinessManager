import json
from datetime import datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

from infrastructure import sale_inventory_consumption as sale_inventory_repository
from models import UserRole
from routers import inventory_stock_adjustments, isud, portal_orders, production


class Result:
    def __init__(self, value):
        self.value = value

    def all(self):
        return self.value

    def first(self):
        return self.value[0] if self.value else None


class Session:
    def __init__(self, records=None, results=()):
        self.records = records or {}
        self.results = iter(results)
        self.exec_calls = 0
        self.added = []

    def get(self, _model, record_id):
        return self.records.get(record_id)

    def exec(self, _statement):
        self.exec_calls += 1
        return Result(next(self.results))

    def add(self, record):
        self.added.append(record)


class AdjustmentSession:
    def __init__(self, inventory):
        self.inventory = inventory
        self.added = []
        self.statements = []
        self.committed = False
        self.rolled_back = False

    def exec(self, statement):
        self.statements.append(statement)
        return Result([self.inventory])

    def add(self, record):
        self.added.append(record)

    def flush(self):
        pass

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def refresh(self, _record):
        pass


def test_sale_inventory_consumption_is_idempotent():
    sale_id = uuid4()
    sale = SimpleNamespace(inventory_consumed_at=datetime.now())
    session = Session(records={sale_id: sale})

    isud._consume_sale_transaction_inventory(session, sale_id)

    assert session.exec_calls == 0


def test_service_sale_consumes_both_linked_included_item_types(monkeypatch):
    sale_id = uuid4()
    service_id = uuid4()
    resource_id = uuid4()
    product_id = uuid4()
    sale = SimpleNamespace(
        id=sale_id,
        company_id="company-1",
        inventory_consumed_at=None,
    )
    sale_item = SimpleNamespace(
        id=uuid4(),
        item_type="service",
        item_id=service_id,
        quantity=2,
        options_json=json.dumps(
            [
                {
                    "linked_inventory_id": str(resource_id),
                    "linked_product_id": str(product_id),
                    "consume_inventory": True,
                    "consume_quantity_per_unit": 1,
                    "quantity": 2,
                }
            ]
        ),
    )
    session = Session(
        records={
            sale_id: sale,
            resource_id: SimpleNamespace(id=resource_id),
            product_id: SimpleNamespace(id=product_id),
        },
        results=(
            [sale_item],
            [],
            [
                SimpleNamespace(
                    inventory_id=product_id,
                    resource_id=resource_id,
                    quantity_per_batch=0.5,
                )
            ],
        ),
    )
    consumed = []
    monkeypatch.setattr(
        sale_inventory_repository,
        "consume_inventory_fifo",
        lambda _session, inventory, quantity, *_args, **_kwargs: consumed.append(
            (inventory.id, quantity)
        ),
    )

    isud._consume_sale_transaction_inventory(session, sale_id)

    assert dict(consumed) == {resource_id: 6, product_id: 4}


def test_inventory_adjustment_requires_a_reason_before_database_access():
    inventory_id = uuid4()
    user = SimpleNamespace(role=UserRole.ADMIN)
    session = Session()

    with pytest.raises(HTTPException) as exc_info:
        isud.adjust_inventory_stock(
            inventory_id,
            {"quantity_delta": 1},
            session,
            user,
        )

    assert exc_info.value.status_code == 400
    assert "reason is required" in exc_info.value.detail
    assert session.exec_calls == 0


def test_positive_stock_adjustment_updates_quantity_and_adds_cost_layer(monkeypatch):
    inventory = SimpleNamespace(
        id=uuid4(),
        company_id="company-1",
        type="product",
        quantity=4,
    )
    session = AdjustmentSession(inventory)
    user = SimpleNamespace(role=UserRole.ADMIN, id=uuid4(), company_id="company-1")
    cost_layers = []
    monkeypatch.setattr(
        inventory_stock_adjustments,
        "add_inventory_cost_layer",
        lambda *args: cost_layers.append(args),
    )

    adjustment = inventory_stock_adjustments.adjust_inventory_stock(
        inventory.id,
        {"quantity_delta": 3, "reason": "cycle count", "unit_cost": 2.5},
        session,
        user,
    )

    assert inventory.quantity == 7
    assert adjustment.quantity_before == 4
    assert adjustment.quantity_after == 7
    assert adjustment.unit_cost == 2.5
    assert adjustment.extended_cost == 7.5
    assert adjustment.reason == "cycle count"
    assert len(cost_layers) == 1
    assert session.committed
    assert not session.rolled_back
    assert "company-1" in session.statements[0].compile().params.values()


def test_negative_stock_adjustment_uses_fifo_and_records_consumption_cost(monkeypatch):
    inventory = SimpleNamespace(
        id=uuid4(),
        company_id="company-1",
        type="product",
        quantity=5,
    )
    session = AdjustmentSession(inventory)
    user = SimpleNamespace(role=UserRole.ADMIN, id=uuid4(), company_id="company-1")
    consumed = []

    def consume_fifo(_session, adjusted_inventory, quantity, *_args):
        adjusted_inventory.quantity -= quantity
        consumed.append(quantity)
        return {"cost_amount": 6.25}

    monkeypatch.setattr(inventory_stock_adjustments, "consume_inventory_fifo", consume_fifo)

    adjustment = inventory_stock_adjustments.adjust_inventory_stock(
        inventory.id,
        {"quantity_delta": -2, "reason": "damaged stock"},
        session,
        user,
    )

    assert consumed == [2]
    assert inventory.quantity == 3
    assert adjustment.quantity_before == 5
    assert adjustment.quantity_after == 3
    assert adjustment.extended_cost == 6.25
    assert session.committed
    assert not session.rolled_back


def test_positive_stock_adjustment_uses_fallback_unit_cost_when_unspecified(monkeypatch):
    inventory = SimpleNamespace(
        id=uuid4(),
        company_id="company-1",
        type="product",
        quantity=1,
    )
    session = AdjustmentSession(inventory)
    user = SimpleNamespace(role=UserRole.ADMIN, id=uuid4(), company_id="company-1")
    fallback_calls = []
    monkeypatch.setattr(
        inventory_stock_adjustments,
        "fallback_unit_cost",
        lambda *_args: fallback_calls.append(True) or 1.75,
    )
    monkeypatch.setattr(inventory_stock_adjustments, "add_inventory_cost_layer", lambda *_args: None)

    adjustment = inventory_stock_adjustments.adjust_inventory_stock(
        inventory.id,
        {"quantity_delta": 2, "reason": "received stock"},
        session,
        user,
    )

    assert fallback_calls == [True]
    assert adjustment.unit_cost == 1.75
    assert adjustment.extended_cost == 3.5


def test_positive_stock_adjustment_rolls_back_if_cost_layer_creation_fails(monkeypatch):
    inventory = SimpleNamespace(
        id=uuid4(),
        company_id="company-1",
        type="product",
        quantity=1,
    )
    session = AdjustmentSession(inventory)
    user = SimpleNamespace(role=UserRole.ADMIN, id=uuid4(), company_id="company-1")

    def fail_cost_layer(*_args):
        raise RuntimeError("cost layer write failed")

    monkeypatch.setattr(inventory_stock_adjustments, "add_inventory_cost_layer", fail_cost_layer)

    with pytest.raises(HTTPException) as error:
        inventory_stock_adjustments.adjust_inventory_stock(
            inventory.id,
            {"quantity_delta": 2, "reason": "received stock", "unit_cost": 1.75},
            session,
            user,
        )

    assert error.value.status_code == 500
    assert "cost layer write failed" in error.value.detail
    assert session.rolled_back
    assert not session.committed


def test_stock_adjustment_route_contract_is_preserved():
    adjustment_routes = {
        (route.path, method)
        for route in isud.router.routes
        for method in getattr(route, "methods", set())
        if route.path.endswith("/inventory/{inventory_id}/adjustments")
    }

    assert ("/inventory/{inventory_id}/adjustments", "POST") in adjustment_routes
    assert ("/inventory/{inventory_id}/adjustments", "GET") in adjustment_routes


def test_stock_adjustment_permission_rejects_users_without_inventory_write(monkeypatch):
    monkeypatch.setattr(
        inventory_stock_adjustments,
        "get_user_permissions_list",
        lambda _user, _session: [],
    )

    with pytest.raises(HTTPException) as exc_info:
        inventory_stock_adjustments._require_stock_adjustment_permission(
            SimpleNamespace(role="employee"),
            None,
        )

    assert exc_info.value.status_code == 403


def test_portal_order_fulfillment_consumes_product_stock_through_fifo(monkeypatch):
    inventory_id = uuid4()
    order_id = uuid4()
    order = SimpleNamespace(id=order_id, company_id="company-1", inventory_deducted_at=None)
    inventory = SimpleNamespace(id=inventory_id, quantity=3)
    order_item = SimpleNamespace(
        item_type="product",
        item_id=inventory_id,
        quantity=2,
        options_json=None,
    )
    session = Session(records={inventory_id: inventory}, results=([order_item], []))
    consumed = []
    monkeypatch.setattr(
        portal_orders,
        "consume_inventory_fifo",
        lambda *args, **kwargs: consumed.append((args, kwargs)),
    )

    portal_orders._deduct_inventory_for_order(session, order)

    assert len(consumed) == 1
    assert consumed[0][0][2] == 2
    assert consumed[0][1]["reference_type"] == "client_order"
    assert order.inventory_deducted_at is not None


def test_production_task_cannot_be_completed_twice():
    schedule_id = uuid4()
    schedule = SimpleNamespace(id=schedule_id, status="completed")
    session = Session(records={schedule_id: schedule})

    with pytest.raises(HTTPException) as exc_info:
        production.complete_production_task(
            schedule_id,
            session,
            SimpleNamespace(),
        )

    assert exc_info.value.status_code == 409
