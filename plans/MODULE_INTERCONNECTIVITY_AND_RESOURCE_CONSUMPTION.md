# BusinessManager: Module Interconnectivity & Resource Consumption Audit

**Document Status:** Architectural Audit & Construction Blueprint  
**Location:** `plans/MODULE_INTERCONNECTIVITY_AND_RESOURCE_CONSUMPTION.md`  
**Purpose:** Technical verification of module linkages across BusinessManager, evaluating resource consumption, inventory depletion, asset reservations, and specifying the exact construction required to close remaining gaps.

---

## 1. Executive Summary & Verification Findings

The founder's architectural principle is that all business modules must be intrinsically linked:
> *"When products are created, the resources should be consumed at the same time... all the modules should be linked... this eliminates high-cost consultants to merge data across disparate applications."*

A rigorous, line-by-line inspection of the source code reveals the following real-world implementation status:

| Inter-Module Linkage | Status | Codebase Verification |
|---|---|---|
| **Manufacturing ➔ Raw Material Consumption** | **FULLY IMPLEMENTED** | [staff-api/routers/production.py:145-185](staff-api/routers/production.py) consumes `ProductResource` via FIFO and increments product stock upon task completion. |
| **Client Portal Orders ➔ Product & Resource Stock** | **FULLY IMPLEMENTED** | [staff-api/routers/portal_orders.py:120-185](staff-api/routers/portal_orders.py) deducts finished stock and component resources upon order fulfillment (`picked_up` / `delivered`). |
| **Retail Sales POS ➔ Product Inventory & Variants** | **FULLY IMPLEMENTED** | [staff-portal/src/pages/Sales.jsx:1570](staff-portal/src/pages/Sales.jsx) and [staff-api/routers/features.py:680-720](staff-api/routers/features.py) deduct unit quantities and variant combination matrices. |
| **Procurement Receiving ➔ Inventory & Cost Layers** | **FULLY IMPLEMENTED** | [staff-api/routers/isud.py:1600](staff-api/routers/isud.py) and [inventory_costing.py](staff-api/inventory_costing.py) add received units to stock and create FIFO cost layers. |
| **Service Completion ➔ Consumable Resource Consumption** | **FULLY IMPLEMENTED** | `staff-api/service_appointments.py` and `staff-api/routers/isud.py` automatically consume linked `ServiceResource` records via FIFO on appointment completion or POS checkout, with low-stock warnings. |
| **Service Scheduling ➔ Asset Unit Reservation & Collision** | **FULLY IMPLEMENTED** | `client-api/routers/bookings.py` and `staff-api/service_appointments.py` check asset unit availability against active appointments, reserve specific `AssetUnit.schedule_id` records (`state='in_use'`), and release locks upon cancellation or completion. |
| **Service Scheduling ➔ Staff Task Generation** | **FULLY IMPLEMENTED** | [staff-api/service_task_automation.py](staff-api/service_task_automation.py) and [isud.py:2050](staff-api/routers/isud.py) automatically spawn and reconcile staff tasks on appointment booking. |

---

## 2. In-Depth Verification of Implemented Linkages

### 2.1 Manufacturing / Production Consumption Loop (VERIFIED BUILT)
In [staff-api/routers/production.py](staff-api/routers/production.py), the platform supports complete Bill of Materials (BOM) resource consumption:
1. When a production run is scheduled (`Schedule.task_type = "production"`), it specifies a target inventory item (`production_item_id`) and batch count (`production_quantity`).
2. When marked complete via `POST /production/tasks/{schedule_id}/complete`:
   - It iterates through all linked `ProductResource` records.
   - For each resource, it calculates `consumed = float(pr.quantity_per_batch) * production_qty`.
   - It calls `consume_inventory_fifo(session, resource_item, consumed, reference_type="production_task", reference_id=schedule.id, company_id=current_user.company_id)`.
   - It aggregates the exact cost of consumed inputs (`known_input_cost`).
   - It increments the finished product's stock: `units_produced = batch_size * production_qty`.
   - It creates an `InventoryCostLayer` for the finished product with the calculated unit cost.
   - If any consumed resource drops below its `min_stock_level`, it returns a `low_stock_warnings` payload.

**Assessment:** This is a fully closed, production-grade operational loop.

### 2.2 Client Portal Order Fulfillment Loop (VERIFIED BUILT)
In [staff-api/routers/portal_orders.py](staff-api/routers/portal_orders.py), when a customer places an order via the client portal:
1. The order arrives in `ClientOrder` and `ClientOrderItem`.
2. When staff advances the order status to `picked_up` or `delivered`, `_deduct_inventory_for_order()` fires:
   - Deducts product stock directly.
   - Inspects whether the product has linked `ProductResource` components and consumes those as well via `consume_inventory_fifo`.
   - Deducts variant combination quantities in `InventoryFeatureCombination` and `InventoryFeatureOptionData`.
   - Stamps `order.inventory_deducted_at = datetime.utcnow()`.

**Assessment:** Fully closed operational loop.

---

## 3. The Missing Links: Analysis & Construction Blueprints

### 3.1 Gap 1: Service Execution ➔ Consumable Resource Consumption

#### The Problem
In service businesses (salons, auto repair, detailing, healthcare, cleaning, catering), delivering a service consumes tangible resources:
- A "Hair Color Treatment" consumes 60ml of developer and 1 tube of dye.
- An "Oil Change" consumes 5 quarts of motor oil and 1 oil filter.
- A "Deep Clean" consumes disinfectant concentrates and cleaning cloths.

In BusinessManager:
- The `ServiceResource` table links `service_id` to `inventory_id` (a `resource` item) with `quantity` and `consumption_rate_pct`.
- Managers can add and edit these in [Form_Service.jsx](staff-portal/src/pages/components/forms/Form_Service.jsx).
- **However**, when an appointment is completed in [Schedule.jsx](staff-portal/src/pages/Schedule.jsx) or checked out in [Sales.jsx](staff-portal/src/pages/Sales.jsx), no code consumes these resources. The resources remain at static inventory counts indefinitely.

#### Construction Blueprint: Service Resource Consumption Engine

```
[ Service Appointment Completed or POS Service Checked Out ]
                            │
                            ▼
           Does Service have linked ServiceResource records?
                            │
                    ┌───────┴───────┐
                   YES              NO
                    │               │
                    ▼               ▼
      For each linked resource:   (Proceed normally)
        consumed_qty = sr.quantity
        consume_inventory_fifo(
          session,
          resource_item,
          consumed_qty,
          reference_type="service_execution",
          reference_id=schedule.id or sale_id
        )
                    │
                    ▼
      Check if resource.quantity <= min_stock_level:
        YES ──► Trigger low-stock replenishment alert / draft PO
```

#### Exact Implementation Location
1. **Trigger Point A (Appointment Completion):**
   In [staff-api/routers/isud.py](staff-api/routers/isud.py), inside `update()` when `table_name == "schedule"` and `record_data.get("status") == "completed"`:
   ```python
   if isinstance(record, Schedule) and record_data.get("status") == "completed" and record.status != "completed":
       _consume_service_resources(session, record, current_user.company_id)
   ```
2. **Trigger Point B (POS Direct Service Sale):**
   In [staff-api/routers/isud.py](staff-api/routers/isud.py) in the sale transaction completion pipeline:
   When a service is sold at the counter without a pre-existing appointment, inspect `SaleItem` records where `item_type == "service"` and execute `_consume_service_resources()`.

---

### 3.2 Gap 2: Service Scheduling ➔ Asset Unit Reservation & Collision Prevention

#### The Problem
Many services require exclusive physical equipment or spaces:
- A dental clinic needs a specific operatory chair (`AssetUnit`).
- An auto shop needs an alignment rack (`AssetUnit`).
- A spa needs a treatment room (`AssetUnit`).

In BusinessManager:
- `ServiceAsset` links services to equipment.
- `AssetUnit` tracks individual machines/rooms (`inventory_id`, `label`, `state`, `schedule_id`).
- [client-api/routers/bookings.py](client-api/routers/bookings.py) checks if a free unit exists via `_check_assets_available()`.
- **However**:
  1. `create_booking()` in `client-api` never updates `AssetUnit.schedule_id = schedule.id` or marks `state = "in_use"`. As a result, multiple clients could theoretically book the same physical chair.
  2. In `staff-portal` ([Schedule.jsx](staff-portal/src/pages/Schedule.jsx)), staff booking an internal appointment can schedule two conflicting services requiring the same equipment simultaneously without warning.

#### Construction Blueprint: Asset Unit Locking & Collision Guard
1. **Asset Collision Check on Internal Schedule Creation:**
   In [staff-api/routers/isud.py](staff-api/routers/isud.py), during `insert()` for `table_name == "schedule"`:
   - Query all `ServiceAsset` rows for the selected `service_id`.
   - For each required asset, verify that at least one `AssetUnit` is available (not claimed by an overlapping active schedule).
   - If unavailable, return HTTP 409: `"Required equipment [Asset Name] is fully booked for this time slot."`
2. **Stamping the Asset Unit Reservation:**
   Upon saving the schedule, link the selected/assigned `AssetUnit.schedule_id = schedule.id`.
3. **Releasing the Asset Unit:**
   When the schedule status transitions to `completed` or `cancelled`, clear `AssetUnit.schedule_id = None`.

---

### 3.3 Gap 3: POS Multi-Item Cart Atomic Stock Finalization

#### The Problem
In [staff-portal/src/pages/Sales.jsx](staff-portal/src/pages/Sales.jsx), when staff checks out a multi-item cart with cash:
- The frontend loops through line items, calls `saleTransactionsAPI.createItem()`, and then invokes `saleTransactionsAPI.consumeInventory(txId)`.
- If a network interruption occurs between item creation and inventory consumption, items may be recorded without stock being deducted.

#### Construction Blueprint: Server-Side Atomic Checkout Pipeline
In [staff-api/routers/isud.py](staff-api/routers/isud.py) or a dedicated `POST /sale_transaction/checkout` endpoint:
- Ingest the transaction and all line items in a single atomic database transaction.
- Iterate over items:
  - If `product`: deduct product inventory using `consume_inventory_fifo` and update variant combinations.
  - If `bundle` / `mix`: deduct underlying component products.
  - If `service`: trigger `_consume_service_resources()`.
- Commit the transaction atomically: if any item fails or stock is invalid, rollback cleanly without orphaned records.

---

## 4. Master Interconnectivity Matrix

The table below maps every cross-module connection across BusinessManager, documenting current capability, data paths, and recommended enhancements:

```
┌─────────────────────┬─────────────────────┬────────────┬──────────────────────────────────────────────────────┐
│ Source Module       │ Target Module       │ Status     │ Mechanism & Data Link                                │
├─────────────────────┼─────────────────────┼────────────┼──────────────────────────────────────────────────────┤
│ Production Schedule │ Inventory (Stock)   │ CONNECTED  │ POST /production/tasks/{id}/complete calls           │
│                     │                     │            │ consume_inventory_fifo & increments product quantity │
├─────────────────────┼─────────────────────┼────────────┼──────────────────────────────────────────────────────┤
│ Client Portal Order │ Inventory (Stock)   │ CONNECTED  │ Status -> 'picked_up'/'delivered' calls              │
│                     │                     │            │ _deduct_inventory_for_order()                        │
├─────────────────────┼─────────────────────┼────────────┼──────────────────────────────────────────────────────┤
│ Purchase Order Recv │ Inventory (Stock)   │ CONNECTED  │ Receiving lines increment inventory.quantity and     │
│                     │                     │            │ append InventoryCostLayer                            │
├─────────────────────┼─────────────────────┼────────────┼──────────────────────────────────────────────────────┤
│ Inventory Min Stock │ Purchase Orders     │ CONNECTED  │ inventory_replenishment.py automatically drafts POs  │
│                     │                     │            │ for preferred suppliers when stock < min_stock       │
├─────────────────────┼─────────────────────┼────────────┼──────────────────────────────────────────────────────┤
│ Service Booking     │ Staff Tasks         │ CONNECTED  │ service_task_automation.py spawns and reconciles     │
│                     │                     │            │ operational tasks on appointment create/reschedule   │
├─────────────────────┼─────────────────────┼────────────┼──────────────────────────────────────────────────────┤
│ POS Sales Checkout  │ Client Loyalty      │ CONNECTED  │ Checkout updates client.membership_points            │
├─────────────────────┼─────────────────────┼────────────┼──────────────────────────────────────────────────────┤
│ POS Sales Checkout  │ Appointments        │ CONNECTED  │ Linked appointment marked is_paid = True             │
├─────────────────────┼─────────────────────┼────────────┼──────────────────────────────────────────────────────┤
│ Service Completion  │ Inventory Resources │ CONNECTED  │ service_appointments.py & isud.py consume linked     │
│                     │                     │            │ resources via FIFO on completion/checkout            │
├─────────────────────┼─────────────────────┼────────────┼──────────────────────────────────────────────────────┤
│ Service Booking     │ Asset Unit Locks    │ CONNECTED  │ bookings.py & service_appointments.py lock physical  │
│                     │                     │            │ AssetUnit.schedule_id; release on complete/cancel    │
├─────────────────────┼─────────────────────┼────────────┼──────────────────────────────────────────────────────┤
│ Client Registration │ Existing Clients    │ CONNECTED  │ client-api/routers/auth.py claim-account flow allows │
│                     │                     │            │ staff-entered clients to verify & claim profile      │
└─────────────────────┴─────────────────────┴────────────┴──────────────────────────────────────────────────────┘
```

---

## 5. Implementation Roadmap to Close All Gaps

1. **Step 1: Construct Service Resource Auto-Consumption**
   - Add helper `consume_service_resources(session, service_id, company_id, reference_id, reference_type)` in `staff-api/inventory_costing.py`.
   - Call this helper in `Schedule` status update (when transition to `completed` occurs) and in POS checkout for service lines.
2. **Step 2: Construct Asset Unit Allocation & Reservation**
   - In `client-api/routers/bookings.py`, update `create_booking` to allocate the first available `AssetUnit` and set `unit.schedule_id = schedule.id`.
   - Add matching asset collision check and reservation logic to `staff-api/routers/isud.py` when staff creates an appointment.
3. **Step 3: Unify POS Checkout Atomic Endpoint**
   - Provide a unified backend checkout handler that atomically writes transaction, items, payment metadata, stock deductions, and service resource consumption in one commit.
