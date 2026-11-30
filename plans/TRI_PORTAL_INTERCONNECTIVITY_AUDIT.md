# BusinessManager: Tri-Portal & API Interconnectivity Audit

**Document Status:** Cross-Portal Architecture & Boundary Audit  
**Location:** `plans/TRI_PORTAL_INTERCONNECTIVITY_AUDIT.md`  
**Purpose:** End-to-end evaluation of data flows, synchronization, permission boundaries, and handoffs between the Company Manager, Staff, and Client portals.

---

## 1. Tri-Portal Architecture Overview

BusinessManager divides user interaction across three distinct web applications, backed by three dedicated FastAPI services sharing a single PostgreSQL database:

```
                  ┌─────────────────────────────────────────────────────────┐
                  │                 NGINX REVERSE PROXY                     │
                  │             (Port 80 / api.vadpivi.com)                 │
                  └──────────────────────────┬──────────────────────────────┘
                                             │
               ┌─────────────────────────────┼─────────────────────────────┐
               ▼                             ▼                             ▼
    /api/v1/company-registration/*       /api/v1/*                   /api/client/*
    ┌──────────────────────┐      ┌──────────────────────┐      ┌──────────────────────┐
    │     COMPANY API      │      │      STAFF API       │      │      CLIENT API      │
    │     (Port 8002)      │      │     (Port 8000)      │      │     (Port 8001)      │
    └──────────┬───────────┘      └──────────┬───────────┘      └──────────┬───────────┘
               │                             │                             │
               ▼                             ▼                             ▼
    ┌──────────────────────┐      ┌──────────────────────┐      ┌──────────────────────┐
    │    COMPANY PORTAL    │      │     STAFF PORTAL     │      │    CLIENT PORTAL     │
    │   (company-portal)   │      │    (staff-portal)    │      │   (client-portal)    │
    │   Port 5175 / Web    │      │   Port 5173 / Web    │      │   Port 5174 / Web    │
    │                      │      │                      │      │                      │
    │  • Tenant Creation   │      │  • Full Back-Office  │      │  • Public Catalog    │
    │  • Plan Selection    │      │  • POS & Checkout    │      │  • Online Booking    │
    │  • Initial Scaffold  │      │  • Schedule & Tasks  │      │  • Web Orders        │
    │  • Company Logs      │      │  • Inventory & BOM   │      │  • Client Account    │
    └──────────┬───────────┘      └──────────┬───────────┘      └──────────┬───────────┘
               │                             │                             │
               └─────────────────────────────┼─────────────────────────────┘
                                             ▼
                        ┌────────────────────────────────────────┐
                        │      SHARED POSTGRESQL DATABASE        │
                        │       (Isolated by company_id)         │
                        └────────────────────────────────────────┘
```

---

## 2. Shared Data Model & Table Ownership

The three APIs operate on the same physical PostgreSQL database. Table access is strictly partitioned by role and API boundary:

| Table Name | Company API | Staff API | Client API | Purpose |
|---|---|---|---|---|
| `company` | **Owner (Create)** | Read / Update | Read-Only | Tenant metadata, active status, plan, branding |
| `app_settings` | **Init** | **Owner (Full CRUD)** | Read-Only | Operating hours, tax rate, Stripe keys, portal theme |
| `user` | **Init (Admin)** | **Owner (Full CRUD)** | None (Forbidden) | Staff credentials, PIN, roles, permissions |
| `client` | None | **Full CRUD** | **Owner (Auth/Profile)** | Client demographic, loyalty points, credentials |
| `inventory` | None | **Owner (Full CRUD)** | Read-Only (Filtered) | Catalog items (products, resources, assets, locations) |
| `service` | None | **Owner (Full CRUD)** | Read-Only (Filtered) | Service menu, prices, durations, categories |
| `schedule` | None | **Owner (Full CRUD)** | Write (Linked Schedule) | Internal appointments, calendar, production tasks |
| `client_booking` | None | Read / Cancel | **Owner (Create/Cancel)** | Customer-facing booking record |
| `client_order` | None | Read / Update Status | **Owner (Create/Pay)** | Customer e-commerce shopping orders |
| `client_order_item` | None | Read-Only | **Owner (Create)** | Line items in customer e-commerce orders |
| `sale_transaction` | None | **Owner (Full CRUD)** | None | In-store POS transactions, receipts |
| `purchase_order` | None | **Owner (Full CRUD)** | None | Supplier procurement and receiving |
| `document` & `blob` | None | **Owner (Full CRUD)** | None (Waivers planned) | Internal contracts, signed files, blobs |
| `attendance` | None | **Owner (Full CRUD)** | None | Employee time clock and attendance |

---

## 3. End-to-End Inter-Portal Data Flows & Handoffs

### 3.1 Flow A: Company Registration ➔ Staff Operations
```
[company-portal] ──(POST /company-registration)──► [company-api]
                                                          │
  1. Insert into company (company_id, name, plan)         │
  2. Hash password & insert into user (role='admin')      │
  3. Initialize app_settings with default values          │
  4. Execute company_scaffold.py (seed units/categories)  │
                                                          ▼
[staff-portal] ◄──(Log In with Admin Credentials)─────────┘
```
- **Handoff Quality:** Seamless. The moment registration completes, the administrator can immediately authenticate at `staff-portal` using the generated `company_id` and credentials.
- **Verification:** Both APIs use the identical BCrypt password hashing routine and identical JWT signing secret.

---

### 3.2 Flow B: Staff Catalog Setup ➔ Client Portal Display
```
[staff-portal: Services.jsx & Inventory.jsx]
                  │
                  ▼ (POST /service or /inventory via staff-api)
          [Shared PostgreSQL]
                  │
                  ▼ (GET /catalog/products or /catalog/services via client-api)
[client-portal: Shop.jsx & Catalog.jsx]
```
- **Handoff Quality:** Instantaneous. As soon as a product or service is created in `staff-portal`, it is queryable by `client-api`.
- **Security Guardrails:**
  - `client-api/routers/catalog.py` strictly filters `Inventory.type == 'product'`. Internal `resource`, `asset`, and `location` items are completely hidden from clients.
  - Inactive or hidden items are excluded.
  - Branding colors, hero text, and company logo uploaded in `staff-portal: Profile.jsx` automatically apply to `client-portal` via `GET /companies/{company_id}/settings`.

---

### 3.3 Flow C: Client Online Booking ➔ Staff Schedule Calendar
```
[client-portal: Schedule Booking]
       │
       ▼ (POST /bookings with JWT)
[client-api: bookings.py]
  1. Acquire PostgreSQL advisory transaction lock
  2. Check employee availability (ServiceEmployee)
  3. Check equipment availability (ServiceAsset / AssetUnit)
  4. Insert into client_booking (status='pending')
  5. Insert into schedule (status='soft_hold' or 'scheduled')
  6. Set booking.schedule_id = schedule.id
       │
       ▼
[staff-portal: Schedule.jsx]
  • Appointment immediately appears on employee's calendar
  • Automatically triggers service_task_automation.py
```
- **Handoff Quality:** High integrity. Uses PostgreSQL transaction advisory locks (`SELECT pg_advisory_xact_lock(...)`) to prevent race conditions during simultaneous booking attempts.
- **Bi-Directional Status:**
  - If staff reschedules the appointment in `Schedule.jsx`, the client sees the updated date in `client-portal: Dashboard.jsx`.
  - If the client cancels in `client-portal`, `client-api` updates both `client_booking.status = 'cancelled'` and `schedule.status = 'cancelled'`.

---

### 3.4 Flow D: Client E-Commerce Order ➔ Staff Fulfillment & Inventory Depletion
```
[client-portal: Cart.jsx & Checkout]
       │
       ▼ (POST /orders/checkout via client-api)
  1. Ingest order and items (status='payment_pending')
  2. Process Stripe card payment
  3. Update order status='ordered', paid_at=now()
       │
       ▼
[staff-portal: Portal Orders Drawer in Sales / Inventory]
       │
       ▼ Staff prepares items and clicks "Fulfilled" (picked_up / delivered)
[staff-api: portal_orders.py]
  1. Updates order status='delivered'
  2. Executes _deduct_inventory_for_order()
  3. Consumes product stock and component resources via FIFO
  4. Decrements variant option combinations
       │
       ▼
[client-portal: OrderHistory.jsx]
  • Client sees live badge update: "Delivered / Picked Up"
```
- **Handoff Quality:** Complete. Real-world inventory deduction is withheld until staff actually fulfills the physical package, preventing inventory ghost-deductions for cancelled orders.

---

## 4. Cross-Portal Identity & Account Bridging

### 4.1 The Dual-Entry Client Challenge
A universal scenario in small business:
1. A client walks into the storefront. Staff creates their profile in `staff-portal: Clients.jsx` (entering Name, Phone, and Email). At this point, the client has **no password**.
2. Later, the client visits `client-portal` to book online or shop.

### 4.2 Current State vs. Recommended Resolution

```
                  ┌──────────────────────────────────────────────┐
                  │ Client Enters Store: Staff Creates Record    │
                  │   client.name = "Jane Doe"                   │
                  │   client.email = "jane@example.com"          │
                  │   client.password_hash = NULL                │
                  └──────────────────────┬───────────────────────┘
                                         │
                                         ▼
                  ┌──────────────────────────────────────────────┐
                  │ Client Visits client-portal to "Register"    │
                  │   Inputs: jane@example.com + new password    │
                  └──────────────────────┬───────────────────────┘
                                         │
                        ┌────────────────┴────────────────┐
                        ▼                                 ▼
         [ Current Behavior ]              [ Seamless Bridging Behavior ]
      Conflict: Email exists             1. Detect existing record with NULL
      409 Conflict Error                 2. Send 6-digit verification code
      (Forces client to contact staff)   3. Upon code entry, stamp password_hash
                                         4. Account successfully claimed!
```

**Implementation Status:**
- The verification infrastructure (`email_verification_code_hash`, `email_verification_expires_at`, `email_delivery.py`) is already implemented on the `client` table.
- Adding a lightweight "Claim Account" handler in [client-api/routers/auth.py](client-api/routers/auth.py) bridges this gap completely without schema alterations.

---

## 5. Security & Permission Boundaries

### 5.1 Token Isolation
- **Staff Tokens (`staff-api`):** Carry `user_id`, `company_id`, and `role` (`admin`, `manager`, `employee`). Enforced by `require_page_permission()` in [staff-api/routers/auth.py](staff-api/routers/auth.py).
- **Client Tokens (`client-api`):** Carry `client_id`, `company_id`, and `role="client"`. Validated by `get_current_client()` in [client-api/auth.py](client-api/auth.py).
- **Cross-Service Defense:** A client token submitted to `staff-api` is rejected with HTTP 401/403 because it lacks staff user credentials. A staff token submitted to `client-api` is rejected because it lacks client credentials.

### 5.2 Multi-Tenant Database Isolation
- All three APIs enforce tenant isolation at the query layer:
  - `staff-api`: `stmt.where(model_class.company_id == current_user.company_id)`
  - `client-api`: `stmt.where(model_class.company_id == company_id)`
  - `company-api`: Scoped to company registration and management.
- Direct cross-company data leakage is structurally impossible at the API boundary.

---

## 6. Summary of Tri-Portal Health & Recommendations

1. **Architecture Verdict: Sound & Modern.** The separation into Staff, Client, and Company portals with dedicated backend APIs sharing a clean multi-tenant database is an exemplary, maintainable design.
2. **Synchronization Verdict: Real-Time via Shared DB.** Because all three APIs query the same live PostgreSQL instance, data changes in one portal reflect immediately in the others without synchronization queues or eventual-consistency lag.
3. **Primary Polish Item: Account Claiming Flow.** Implement the "Claim Existing Account" self-service path in `client-api` so clients entered by staff in-store can effortlessly activate their client portal accounts.
