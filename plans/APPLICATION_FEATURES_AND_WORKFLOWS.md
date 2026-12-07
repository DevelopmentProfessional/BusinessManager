# BusinessManager: Application Features & Workflows Guide

**Document Status:** Comprehensive Feature & Workflow Catalog  
**Location:** `plans/APPLICATION_FEATURES_AND_WORKFLOWS.md`  
**Purpose:** Exhaustive documentation of all features, capabilities, and end-to-end business workflows supported by the BusinessManager platform.

---

## 1. System Architecture & Portals Overview

BusinessManager delivers an integrated business operations suite through three dedicated portal surfaces and three corresponding backend services, all sharing a multi-tenant PostgreSQL database isolated by `company_id`:

```
┌────────────────────────────────────────────────────────────────────────┐
│                          BUSINESSMANAGER PLATFORM                      │
├─────────────────────┬──────────────────────────┬───────────────────────┤
│ COMPANY MANAGER     │ STAFF & OPERATIONS       │ CLIENT SELF-SERVICE   │
│ PORTAL              │ PORTAL                   │ PORTAL                │
│ (company-portal)    │ (staff-portal)           │ (client-portal)       │
│ Port 5175 / Web     │ Port 5173 / Web          │ Port 5174 / Web       │
├─────────────────────┼──────────────────────────┼───────────────────────┤
│ Company API         │ Staff API                │ Client API            │
│ (company-api :8002) │ (staff-api :8000)        │ (client-api :8001)    │
│ /api/v1/company-... │ /api/v1/*                │ /api/client/*         │
├─────────────────────┴──────────────────────────┴───────────────────────┤
│ Shared PostgreSQL Database (RDS) — Isolated via company_id             │
└────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Module 1: Company Registration & Onboarding

### Overview
Managed through `company-portal` and `company-api`, this module handles the creation, setup, and initialization of new business tenants.

### Key Capabilities
- **Multi-Tenant Scaffolding:** Generates a unique `company_id` and initial administrator user.
- **Pre-Configured Industry Templates:** Initializes default categories, units, and initial operational settings based on the company's industry type.
- **Subscription Feature Gating:** Assigns plan tiers (`subscription_plan`, `subscription_features_json`) to control which features and pages are enabled for the tenant.

### End-to-End Workflow: Company Creation
1. Owner navigates to `company-portal` and submits company name, administrator credentials, contact information, and business category.
2. `company-api` creates the `company` record, hashes the administrator password, creates the root `user` record with role `admin`, and initializes `app_settings`.
3. System triggers `company_scaffold.py` to seed standard units of measure, starter categories, and document status lookups.
4. The administrator is immediately ready to log in to `staff-portal`.

---

## 3. Module 2: Client Management & CRM

### Overview
Located at `staff-portal/src/pages/Clients.jsx`, this module centralizes client profiles, communication history, membership loyalty programs, and financial interactions.

### Key Capabilities
- **Client Profiles:** Stores contact details, addresses, company relationships, and free-form staff notes.
- **Managed Status Lookups:** Company-scoped `client_status` (e.g., Active, VIP, Prospect, Inactive).
- **Membership & Loyalty Points:** Tracks membership tier (Bronze, Silver, Gold, Platinum), join dates, expiration dates, and accumulated loyalty points.
- **Client Audit & History:** Consolidated view of past appointments, sales receipts, purchased subscriptions, and attached signed documents.

### End-to-End Workflow: Client Onboarding & Servicing
1. **Creation:** Staff clicks "New Client" in the Clients page, entering contact details and optional initial membership tier.
2. **Appointment Scheduling:** Client is selected in `Schedule.jsx` for an upcoming service.
3. **Checkout & Point Accrual:** At checkout in `Sales.jsx`, the client is linked to the transaction. Points accumulate automatically based on spend.
4. **History Review:** Staff opens the Client detail drawer to view all past invoices, upcoming appointments, and signed liability waivers.

---

## 4. Module 3: Inventory, Products & Materials

### Overview
Located at `staff-portal/src/pages/Inventory.jsx`, this module manages physical items across six distinct item types with full FIFO cost tracking.

### Item Types & Roles
1. **Product (`product`):** Finished goods available for direct retail sale or e-commerce ordering.
2. **Resource (`resource`):** Raw materials, components, and consumable supplies used in production recipes or consumed during service execution.
3. **Asset (`asset`):** Physical equipment, machinery, treatment chairs, or vehicles tracked by individual units (`asset_unit`) and reserved during services.
4. **Location (`location`):** Physical rooms, bays, or venues where services or manufacturing occur.
5. **Bundle (`bundle`):** Fixed groupings of multiple products sold together as a package.
6. **Mix (`mix`):** Flexible product bundles where customers choose components from configured categories.

### Key Capabilities
- **Descriptive Features & Option Matrices:** Define reusable attributes (Size, Color, Material). Generate full multi-attribute variant combinations with independent stock counts.
- **FIFO Cost Layer Tracking:** When items are received from suppliers or produced internally, an `InventoryCostLayer` records unit cost and available quantity. Stock deductions deplete the oldest cost layer first.
- **Audited Stock Adjustments:** Direct manual changes to stock quantities require an audited reason (damaged, loss, stock count, correction) and cannot bypass audit logging.
- **Multi-Image Support:** Up to multiple images per item stored directly as binary blobs or external URLs.
- **Units of Measure:** Granular stock units (e.g., ml, grams, units) paired with procurement purchase units (e.g., case of 24, box of 100).

### End-to-End Workflow: Manufacturing / Production Batch
1. **Recipe Definition:** Product is linked to required raw materials via `ProductResource` (e.g., 200ml Base Oil + 10ml Fragrance per bottle) and production equipment via `ProductAsset`.
2. **Scheduling:** Manager creates a production task in `Schedule.jsx` specifying the product and batch quantity.
3. **Execution:** Operator performs the batch and clicks "Complete Production Task" in `staff-portal`.
4. **Automatic Stock Update:** System calls `POST /production/tasks/{id}/complete`:
   - Decrements raw material resources from inventory via FIFO.
   - Increases finished product stock by `batch_size * quantity`.
   - Creates a new `InventoryCostLayer` for the finished product based on the aggregated input material costs.

---

## 5. Module 4: Services & Task Automation

### Overview
Located at `staff-portal/src/pages/Services.jsx`, this module configures the business’s service catalog, pricing models, resource dependencies, and operational workflows.

### Key Capabilities
- **Pricing & Billing Modes:** Supports one-time services, recurring subscriptions (day, week, month, year), service packages, and usage-based billing.
- **Operational Dependencies:** Links services to:
  - Consumable resources (`service_resource`)
  - Equipment assets (`service_asset`)
  - Qualified employees (`service_employee`)
  - Designated service locations (`service_location`)
- **Service Add-Ons:** JSON-configured optional upgrades selectable during booking (e.g., deep conditioner add-on for a hair service).
- **Service Task Automation:** Configurable rules that automatically spawn operational staff tasks upon appointment booking (e.g., "Prepare room 15 minutes before", "Follow up with client 2 days after").

### End-to-End Workflow: Service Setup & Task Generation
1. Manager creates service "Deluxe Vehicle Detailing" ($150, 90 mins).
2. Manager links qualified technicians, required wash bay (location), pressure washer (asset), and detailing wax (resource).
3. Manager configures an automation rule: "Pre-wash vehicle inspection" due at appointment start, assigned to attending technician.
4. When appointment is booked, the system automatically creates the scheduled tasks. Technicians view and check off tasks in their staff notifications drawer.

---

## 6. Module 5: Scheduling & Calendar Management

### Overview
Located at `staff-portal/src/pages/Schedule.jsx`, this module handles all operational calendar events: appointments, meetings, shift schedules, and production runs.

### Key Capabilities
- **Multi-View Calendar:** Day, Week, Month, and Agenda views with employee filtering.
- **Appointment Lifecycle:** Tracks states: `scheduled`, `soft_hold`, `confirmed`, `in_progress`, `completed`, `cancelled`, `no_show`.
- **Conflict Prevention:** Checks employee availability and operating hours to prevent double-booking.
- **Recurring Series:** Supports daily, weekly, bi-weekly, and monthly recurring appointments with recurrence end dates or count limits.
- **Linked Sale Transactions:** Appointments track `is_paid` status and link directly to POS `sale_transaction` records.

### End-to-End Workflow: Appointment Booking & Service Delivery
1. Staff opens Schedule, clicks an open time slot, and selects Client and Service.
2. System populates service duration, pricing, and filters available qualified employees.
3. Upon save, service task automation rules fire, creating preparatory tasks.
4. On appointment day, staff marks status `completed`.
5. Staff clicks "Pay / Checkout" directly from the appointment drawer, opening the POS cart pre-populated with the service and client details.

---

## 7. Module 6: Point of Sale (POS) & Checkout

### Overview
Located at `staff-portal/src/pages/Sales.jsx`, the POS provides high-speed register checkout for retail products, services, package mixes, and subscriptions.

### Key Capabilities
- **Multi-Item Unified Cart:** Add products, services, subscriptions, and custom package mixes in a single transaction.
- **Persistent Staff Draft Carts:** Draft cart items persist in `employee_sales_cart` so staff can step away or switch devices without losing cart contents.
- **Advanced Discount & Promotions Engine:**
  - Automatic line-item discounts (percentage or fixed off).
  - Automatic cart-level promotions (e.g., "Spend $100 get $10 off").
  - Selectable cart deals (coupons or promotional vouchers).
  - Stacking controls: "best deal wins" vs. "stack all applicable deals".
- **Multi-Modal Payments:**
  - Cash payment with change calculation.
  - Credit/Debit card processing via integrated Stripe Checkout / PaymentIntents.
  - Split tax and tip support with configurable company tax rate.
- **Instant Quotation Generation:** Convert any active cart into a formal PDF quote with client email delivery.

### End-to-End Workflow: POS Retail & Service Sale
1. Staff selects items from the grid or scans barcode/SKU.
2. If client is present, staff attaches client to cart (applying loyalty tier discounts automatically).
3. If an appointment was linked, service price and details load automatically.
4. Staff selects payment method:
   - **Cash:** Staff enters cash tendered; system calculates change and completes sale.
   - **Card (Stripe):** System initializes Stripe checkout session or PaymentIntent, processing payment securely.
5. On completion, stock levels decrease, the invoice is saved to `sale_transaction`, and a receipt is optionally emailed to the client.

---

## 8. Module 7: Suppliers, Procurement & Auto-Restock

### Overview
Located at `staff-portal/src/pages/Suppliers.jsx`, this module manages vendor relationships, purchase orders (POs), shipment receiving, and inventory replenishment.

### Key Capabilities
- **Supplier Directory:** Contact details, addresses, shipping rates, and email verification.
- **Preferred Supplier Mapping:** Link suppliers to inventory items (`supplier_product`) with preferred vendor flags.
- **Purchase Order Lifecycle:** `draft` ➔ `ordered` ➔ `partially_received` ➔ `received` ➔ `cancelled`.
- **Receiving & Cost Tracking:** Record partial or full shipments. Receiving automatically updates on-hand stock and creates FIFO cost layers reflecting actual vendor purchase prices.
- **Automated Restock Engine:** Evaluates current stock against `min_stock_level` and procurement lead days to automatically draft replenishment purchase orders on a scheduled or immediate basis.

### End-to-End Workflow: Replenishment & Receiving
1. An item drops below its `min_stock_level`.
2. The replenishment engine generates a draft `PurchaseOrder` for the item's preferred supplier.
3. Manager reviews the draft in `Suppliers.jsx`, adjusts quantities, and clicks "Send Order" (emailing the PO to the supplier). Status moves to `ordered`.
4. When shipment arrives, warehouse staff opens the PO and clicks "Receive Items".
5. Staff enters received quantities and unit costs. System increments `inventory.quantity` and registers new `InventoryCostLayer` records.

---

## 9. Module 8: Documents, E-Signatures & Workflow Approvals

### Overview
Located at `staff-portal/src/pages/Documents.jsx` and `Editor_Document.jsx`, this module handles legal agreements, client waivers, staff contracts, and structured approval pipelines.

### Key Capabilities
- **Database Blob Storage:** Documents are securely stored in PostgreSQL (`document_blob`), eliminating external storage dependencies and orphaned disk files.
- **Entity Association:** Attach documents to any entity (`client`, `employee`, `inventory`, `schedule`, `service`) via `entity_type` and `entity_id`.
- **E-Signature Workflow:** Canvas-based electronic signature capture with timestamps, signer identity, and tamper-evident audit fields.
- **Multi-Stage Approval Workflows:** Configure `WorkflowTemplate` definitions with ordered stages, assigned approvers, decision tracking (Approved, Rejected, Waived), and reason notes.

### End-to-End Workflow: Client Waiver Signing
1. Staff selects a client and creates a document from the "Liability Waiver" template.
2. The document is presented to the client on a tablet or sent via email.
3. The client reviews terms and signs on-screen via the signature canvas.
4. System sets `is_signed=True`, timestamps the signature, converts the vector drawing to a PNG blob, and links the document permanently to the client's profile.

---

## 10. Module 9: Employees, Attendance & Payroll

### Overview
Located at `staff-portal/src/pages/Employees.jsx`, this module manages the workforce, time and attendance, scheduling availability, and payroll calculation.

### Key Capabilities
- **Role-Based Access Control (RBAC):** Three primary tiers (`admin`, `manager`, `employee`) enhanced with granular page permissions (`read`, `write`, `delete` per functional area).
- **Time Clock & Attendance:** PIN-based clock-in/out kiosk with automatic lunch-break deductions and total hour tracking.
- **Leave Management:** Staff submit leave requests (`sick`, `vacation`, `personal`); managers review and approve/reject with schedule conflict warnings.
- **Payroll Processing:** Supports both hourly wages (calculated from audited attendance hours) and fixed salaries, with encrypted employee payment methods (`employee_payment_method`).

---

## 11. Module 10: Client Self-Service Portal

### Overview
Managed in `client-portal` via `client-api`, this customer-facing application empowers clients to book services and purchase products 24/7.

### Key Capabilities
- **Public Company Catalog:** Browse bookable services and retail products with category filtering, image galleries, and pricing.
- **Self-Service Online Booking:**
  - Select service, provider, date, and time slot.
  - Real-time slot conflict checking with PostgreSQL transaction advisory locks to guarantee zero double-bookings.
  - Soft hold (reserve slot, pay at business) vs. Locked hold (Stripe pre-payment required).
- **Online Shopping Cart & Checkout:** Add products and services to cart with Stripe credit card processing.
- **Client Account Hub:** View upcoming appointments, reschedule/cancel appointments, track order fulfillment status, and review payment history.

---

## 12. Summary Feature Matrix

| Functional Area | Primary User | Key Operations | Linked Database Entities |
|---|---|---|---|
| **Company Admin** | Company Owner | Setup company, configure Stripe, set portal branding | `company`, `app_settings` |
| **Client Management** | Staff / Manager | Create clients, manage loyalty points, view history | `client`, `client_status` |
| **Inventory & Variants** | Staff / Manager | Stock tracking, FIFO costs, variant options, images | `inventory`, `inventory_feature`, `inventory_cost_layer` |
| **Manufacturing** | Production Staff | Run batch jobs, consume raw materials, output products | `schedule`, `product_resource`, `product_asset` |
| **Services & Recipes** | Manager | Setup service menu, define durations, link consumables | `service`, `service_resource`, `service_asset` |
| **Scheduling** | Staff / Client | Book appointments, recurring series, assign staff | `schedule`, `client_booking`, `schedule_attendee` |
| **Point of Sale** | Cashier / Staff | Register checkout, apply discounts, cash/Stripe, receipts | `sale_transaction`, `sale_item`, `employee_sales_cart` |
| **Procurement** | Purchasing Agent | Issue POs, receive stock, track lead days, auto-restock | `supplier`, `purchase_order`, `purchase_order_receiving` |
| **Document E-Sign** | Staff / Client | Upload documents, e-sign waivers, approval workflows | `document`, `document_blob`, `workflow_instance` |
| **Time & Payroll** | Staff / Manager | Clock in/out, approve leave, compute hourly/salary pay | `attendance`, `leave_request`, `user` |
| **Client Web Portal** | End Consumer | Online booking, e-commerce cart, account dashboard | `client_booking`, `client_order`, `client_cart_item` |
