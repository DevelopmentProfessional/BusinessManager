# SOLID Refactoring Roadmap

## Purpose and status

This document is the working reference and completion checklist for moving BusinessManager from its current structure toward a maintainable, testable architecture that applies SOLID principles where they provide practical value.

**Current status:** Refactoring authorized on 2026-12-07. Inventory demand estimation, image routing, stock-adjustment rules, sale stock-consumption, and dedicated document file routes now have more focused boundaries. The broader roadmap remains in progress.

This is a gradual transformation, not a rewrite. Preserve existing behavior, API contracts, permissions, and data unless a change is separately approved. Keep the application deployable after each phase. Check off work only after its validation criteria pass and record evidence in the progress log.

## Goals

- Separate HTTP handling, application workflows, business rules, and technical integrations.
- Make business behavior testable without running the web server or connecting to production services.
- Reduce change impact across unrelated domains.
- Prepare database changes, background work, and uploaded files for reliable operation as the application grows.
- Keep existing portals and APIs working throughout the migration.

## Non-goals and guardrails

- Do not rewrite the application or introduce microservices as a prerequisite.
- Do not create an interface, class, or abstraction for every function.
- Do not change API paths or response shapes as an incidental result of refactoring.
- Do not combine unrelated feature work with structural changes.
- Do not change database ownership or deployment behavior without an explicit migration and rollback plan.
- Do not mark an item complete based only on code being moved or a build succeeding; use the specific behavior and validation criteria below.

## Target architecture

Use the existing service boundaries and evolve each backend toward a modular monolith with clear dependency direction. Folder names may be adapted to fit current conventions; the responsibilities and import rules are the important part.

```text
<api-service>/
  api/              # HTTP routes, request/response validation, HTTP error mapping
  application/      # Use cases and workflow orchestration
  domain/           # Business rules, policies, and domain-level types
  infrastructure/   # Database, file storage, email, payments, and other adapters
  migrations/       # Versioned database schema changes
  workers/          # Scheduled and background work
```

### Dependency rules

1. `api` may call `application`; it owns HTTP concerns only.
2. `application` coordinates domain behavior and dependencies; it does not depend on FastAPI or SQLModel.
3. `domain` contains business rules and does not import HTTP, persistence, or infrastructure modules.
4. `infrastructure` implements persistence and external-system adapters needed by inner layers.
5. Composition/startup code wires implementations to use cases. Dependencies point inward; business rules do not import concrete database sessions, filesystem paths, or provider clients.
6. Preserve current public interfaces during extraction. Use a compatibility wrapper or adapter where needed rather than forcing unrelated portal changes.

### SOLID application guide

- **Single Responsibility Principle (SRP):** A module should have one cohesive reason to change. Split mixed route, business, persistence, and integration responsibilities.
- **Open/Closed Principle (OCP):** New domain behavior should normally be added through focused use cases or policies, not by accumulating special cases in a generic route.
- **Liskov Substitution Principle (LSP):** Where implementations are interchangeable, define observable behavior and verify every implementation satisfies it. Do not invent inheritance hierarchies where composition is simpler.
- **Interface Segregation Principle (ISP):** Keep dependency contracts small and purpose-specific. Avoid one broad repository or service interface that every workflow must implement.
- **Dependency Inversion Principle (DIP):** High-level business workflows depend on stable abstractions or explicit ports; infrastructure supplies concrete implementations at the composition boundary.

## Work plan and completion checklist

Phases are ordered dependencies. A phase may be marked complete only after all its checklist items and acceptance checks pass. Record commands, test names, and any approved deviations in the progress log.

### Phase 0 — Baseline and safety net

- [ ] Inventory the highest-value user workflows and their current routes, data changes, integrations, and affected portals.
- [ ] Map database tables to their owning API/service, including tables shared by staff and client APIs.
- [x] Identify existing tests, validation commands, deployment steps, and known behavior that must remain unchanged. The staff API has focused workflow tests, the root build runs the strict button audit and staff-portal build, and `setup_server.sh` defines the production API deployment. The full staff test run currently has five attendance-clock failures; see the retry log below.
- [ ] Add or improve focused regression tests for sign-in/permissions, inventory changes, sales checkout, scheduling, documents, and client orders before extracting their implementation.
- [ ] Record representative API contracts and permission expectations for any routes selected for refactoring.

**Validation / done criteria**

- Tests exercise the current behavior before refactoring and fail when a meaningful behavior is deliberately broken.
- A developer can run the relevant targeted tests and frontend checks using documented commands.
- Database ownership and service boundaries are recorded well enough to plan safe migrations.
- Baseline failures and existing limitations are documented rather than silently attributed to later changes.

### Phase 1 — Architecture boundaries and first vertical slice

- [x] Agree and document import/dependency rules for `api`, `application`, `domain`, and `infrastructure`.
- [x] Select one lower-risk, representative workflow and trace its demand-history query, weighted policy, and scheduled replenishment caller.
- [x] Keep the existing session-based estimation entry point as a compatibility adapter and delegate the estimation workflow to an application use case.
- [x] Isolate demand-history persistence behind a small repository protocol and SQLModel adapter.
- [x] Preserve the existing session-based `estimate_daily_usage` call signature and replenishment behavior during extraction.
- [x] Add focused application- and domain-level tests that run without the API server or production database.
- [x] Document the demonstrated layer/import pattern and validation commands below.

**Validation / done criteria**

- Existing workflow regression tests still pass with unchanged replenishment behavior and interface.
- Application use-case tests run with in-memory/fake dependencies and do not require production credentials.
- Domain/application modules do not import FastAPI, SQLModel sessions, or concrete infrastructure implementations.
- The new structure improves isolation without adding unused abstractions.

### Phase 2 — Decompose the high-coupling staff API workflows

- [ ] Split the generic responsibilities in `staff-api/routers/isud.py` into domain-focused routes and application workflows.
- [ ] Prioritize inventory and sales behavior because their data-integrity consequences are high.
- [x] Extract inventory-image HTTP endpoints into `staff-api/routers/inventory_images.py`, keeping them mounted under the existing ISUD prefix.
- [x] Extract the stock-adjustment POST endpoint and its write-permission guard into `staff-api/routers/inventory_stock_adjustments.py`, preserving its existing route and compatibility imports.
- [x] Isolate manual stock-adjustment input and quantity rules in a pure domain policy, with direct tests for validation, fractional resource quantities, type restrictions, and negative-stock prevention.
- [x] Move sale stock-consumption behavior out of the generic ISUD module into `staff-api/inventory_sales.py`, retaining the existing call compatibility for checkout and webhook flows.
- [x] Separate sale-consumption planning, application orchestration, and SQLModel persistence into domain, application, and infrastructure modules while retaining the existing session-based compatibility entry point.
- [x] Move shared upload-directory and legacy path resolution into `staff-api/file_storage.py` for reuse by document CRUD and inventory images.
- [ ] Extract document/file workflows from generic entity operations into a focused document capability.
- [ ] Separate generic CRUD behavior from special-case entity business rules; retain generic behavior only where it is genuinely shared.
- [ ] Move serialization and request/response mapping out of business workflows where doing so clarifies boundaries.
- [x] Keep the extracted image endpoint paths, methods, upload constraints, and company access checks unchanged.
- [x] Add focused route-contract and inventory-image tests for URL creation, uploads, update/delete, response bytes, and cross-company access.
- [x] Move dedicated document file, editing, signing, OnlyOffice, and assignment routes from `staff-api/main.py` into `staff-api/routers/document_files.py` while preserving existing paths and methods.
- [x] Route document file writes, blob add/upsert, and deletion from both dedicated endpoints and generic ISUD through `staff-api/infrastructure/document_storage.py`.
- [ ] Move document-specific metadata creation and dependent-record handling out of generic ISUD CRUD into an application workflow.
- [ ] Remove remaining duplicated logic only after equivalent behavior is covered by tests.

**Validation / done criteria**

- Regression tests cover inventory adjustments, sale finalization/stock consumption, document operations, and permission enforcement.
- Existing portal workflows work against the unchanged API contract.
- Each extracted route primarily handles HTTP concerns and delegates business decisions.
- Domain workflows can be tested independently of FastAPI and the live database.
- No migration or destructive data change is introduced as a side effect of moving code.

### Phase 3 — Reduce startup and schema-change coupling

- [ ] Inventory all schema creation, custom migrations, seed operations, and startup hooks across staff, client, and company services.
- [ ] Choose and document one controlled migration mechanism and an explicit owner for shared-database schema changes.
- [ ] Move schema changes out of routine request-serving process startup into a deployment/release step.
- [ ] Make migrations ordered, repeatable, observable, and safe to resume after failure.
- [ ] Define service startup behavior when the database is unavailable or at an incompatible schema version.
- [ ] Document forward/rollback or recovery procedures for each migration; use forward fixes where rollback is unsafe.

**Validation / done criteria**

- A new deployment applies pending schema changes once in a controlled step before dependent services receive traffic.
- Starting additional API processes does not cause competing schema initialization or migration work.
- Migration tests cover both a fresh database and an upgrade from a representative prior schema.
- Failure and recovery instructions are tested or rehearsed in a non-production environment.

### Phase 4 — Isolate background jobs and shared resources

- [ ] Move scheduled work out of ordinary API process lifecycle into an explicit worker or scheduler boundary.
- [ ] Ensure only one execution of a scheduled job is active across multiple processes/instances, using a reliable coordination mechanism.
- [ ] Make jobs safe to retry; define idempotency, locking, failure reporting, and operational visibility.
- [ ] Inventory files currently written to instance-local disk and identify retention, access, and recovery requirements.
- [ ] Move user-uploaded files to durable shared storage or document an equivalent multi-instance-safe storage design.
- [ ] Add storage adapter tests for authorization, missing objects, upload/download behavior, and failures.
- [ ] Document expected database connection consumption per service/process and set deployment limits accordingly.

**Validation / done criteria**

- Running multiple API processes does not duplicate scheduled side effects.
- A job failure is visible and can be retried without corrupting data or duplicating completed work.
- Any API instance can access user files without relying on another instance's local filesystem.
- Database pool sizing stays within the configured PostgreSQL connection budget under the intended process count.

### Phase 5 — Complete modularization and enforce the architecture

- [ ] Apply the proven boundaries to remaining staff API domains in small, independently reviewable slices.
- [ ] Review client API and company API for the same responsibilities and apply the pattern where appropriate; do not copy staff-only abstractions unnecessarily.
- [ ] Keep authentication, authorization, tenant/company scoping, and audit behavior explicit at the relevant use-case boundaries.
- [ ] Add automated checks for forbidden imports/dependencies between architecture layers.
- [ ] Add CI gates for focused backend tests, frontend build/audits, formatting/linting, and relevant architecture checks.
- [ ] Update developer documentation with module ownership, dependency rules, local test commands, and how to add a new workflow.
- [ ] Remove transitional wrappers only after all call sites are migrated and compatibility is no longer needed.

**Validation / done criteria**

- New code cannot introduce prohibited inward-to-outward dependencies without a failing check.
- Representative workflows pass regression and application-level tests across affected portals/APIs.
- A developer can locate the route, use case, business rules, and infrastructure implementation for a capability without navigating a monolithic handler.
- CI validates the agreed architecture and required behavior on every change.

### Phase 6 — Scale-readiness verification

- [ ] Define expected traffic, latency, availability, data volume, and recovery targets before changing deployment scale.
- [ ] Measure API latency, error rates, worker/job health, database connection use, query performance, and storage behavior.
- [ ] Load-test representative high-cost workflows and identify bottlenecks before increasing instance/process counts.
- [ ] Verify multi-instance behavior for scheduled work, file access, authentication/session behavior, and database connection limits.
- [ ] Document deployment, rollback, backup/restore, and incident-response procedures.
- [ ] Revisit architecture choices using observed bottlenecks; avoid introducing new services or abstractions without a measured need.

**Validation / done criteria**

- Measured tests meet agreed targets or produce a prioritized, evidence-based remediation list.
- Horizontal scaling does not duplicate jobs, lose uploaded files, or exceed the database connection budget.
- Restore and rollback procedures have been exercised outside production.

## Definition of done for every refactoring change

- [ ] The change addresses one cohesive responsibility and is small enough to review independently.
- [ ] Existing behavior and public contracts are preserved, or intentional changes are explicitly approved and documented.
- [ ] Focused tests cover introduced or moved behavior, including relevant failure/permission cases.
- [ ] Tests, lint/build checks, and architecture checks relevant to the change pass.
- [ ] No secrets, production data, or unrelated generated files are included.
- [ ] Affected application surfaces have been considered: staff API/portal, client API/portal, and company API/portal as applicable.
- [ ] The change includes necessary developer documentation and an operational/rollback note when deployment or data behavior changes.
- [ ] Checklist status and validation evidence are updated below.

## Progress and validation log

| Date | Phase/item | Work completed | Validation evidence | Status |
|---|---|---|---|---|
| 2026-12-07 | Roadmap document | Created this phased strategy and operational checklist. No refactoring was started. | Reviewed the plan for ordered prerequisites, acceptance criteria, test expectations, deployment/data safeguards, and explicit user authorization before implementation. | Complete |
| 2026-12-07 | Phase 1: inventory demand-estimation slice | Separated the usage policy, application workflow/repository protocol, and SQLModel adapter while preserving the existing session-based entry point. Added isolated domain and application tests. | Focused regression command: 54 passed. `compileall` passed. AST dependency check passed for domain/application. Root `npm run build` passed; strict button audit found 0 findings. `git diff --check` passed. | Complete |
| 2026-12-07 | Phase 2: inventory image routes | Extracted inventory-image endpoints and shared path resolution from the generic router; preserved paths and authorization behavior. Added focused route/behavior tests. | `tests/test_inventory_image_routes.py`: 7 passed. Final full staff suite: 120 passed, 5 attendance-clock tests failed. Root build and strict audit passed; Python compilation and diff whitespace checks passed. | Partial; image slice complete |
| 2026-12-07 | Phase 2: stock-adjustment POST route | Moved the stock-adjustment POST handler and its write-permission guard to a focused router, mounted under the existing ISUD router, while keeping legacy imports available. The GET endpoint remains in `isud.py` because its authorization depends on the generic ISUD permission resolver. | Inventory workflow and image tests: 14 passed, including POST/GET route contract and validation-before-database checks. Inventory replenishment and costing tests: 11 passed. | Partial; POST slice complete |
| 2026-12-07 | Phase 2: sale inventory-consumption workflow | Added a pure domain planner, an application use case with a narrow repository protocol, and a SQLModel adapter for loading, FIFO consumption, feature deductions, and sale marking. Kept the session-based compatibility function so checkout and webhook callers remain unchanged; transaction ownership remains with those callers. | Core sale workflow tests: 29 passed; combined inventory/storage/sales regression set: 61 passed. Latest full staff suite: 150 passed, 5 attendance-clock tests failed with the same fake-session result exhaustion. | Partial; vertical slice separated, broader route/module decomposition remains |
| 2026-12-07 | Phase 2: stock-adjustment policy and quality pass | Moved request validation and stock quantity rules into a dependency-free domain policy. Added positive/negative adjustment, tenant-filter, fallback-cost, rollback, storage-path, and annual-demand-weighting regression coverage; removed a redundant identical `ModuleNotFoundError` import fallback in the touched replenishment module. | Focused inventory/storage suite: 47 passed. Full staff suite at that point: 137 passed, 5 attendance-clock tests failed with the same fake-session result exhaustion. `compileall` and `git diff --check` passed. | Partial; policy boundary complete |
| 2026-12-07 | Phase 2: document file routes | Moved document upload, file serving/download, content and binary editing, signing, OnlyOffice, and assignment endpoints from `main.py` to `routers/document_files.py`, reusing the shared upload-path resolver. Left metadata CRUD and its multipart upload/delete special cases in `isud.py` for the next document slice. | `test_document_file_routes.py`: 5 passed, including mounted route contract, upload/blob persistence, file-blob restoration, content fallback, and tenant/owner access. Latest full staff suite: 155 passed, 5 known attendance-clock failures. | Partial; dedicated routes extracted |
| 2026-12-07 | Phase 2: shared document storage | Added a persistence/file adapter for uploaded-file writes, content rewrites, blob add/upsert, and file deletion. Reused it in the document router and generic ISUD multipart create/delete paths; the generic route still owns document metadata and lifecycle logic. | `test_document_file_routes.py` and `test_document_storage.py`: 10 passed, including generic multipart creation, file/blob persistence, legacy path resolution, and route access/contract. | Partial; storage boundary extracted |
| 2026-12-07 | Full staff API suite / attendance retry | Ran the complete suite and independently retried the attendance-clock file. | First full run: 112 passed, 5 failed; second full run: 120 passed, 5 failed; later runs: 137, 150, 155, then 160 passed with the same five attendance fake-session failures. | Incomplete; recorded |

### Refactoring authorization

- [x] User has explicitly authorized starting implementation.
- Authorization date/scope: 2026-12-07; apply the roadmap to the project, preserve behavior, validate changes, and record unresolved work separately.
- Approved first slice: inventory demand estimation (domain policy + application workflow + SQLModel repository adapter).

## Completed work in this execution

- Added `staff-api/domain/inventory_replenishment.py` for the pure usage-estimation policy.
- Added `staff-api/application/inventory_replenishment.py` for the use case and its narrow `InventoryConsumptionRepository` protocol.
- Added `staff-api/infrastructure/inventory_replenishment.py` for the SQLModel query adapter.
- Kept the existing `inventory_replenishment.estimate_daily_usage(session, inventory, now)` interface and delegated its work through the new layers.
- Added independent policy and application tests using deterministic timestamps and a fake repository.
- Extracted inventory image endpoints from `staff-api/routers/isud.py` into `staff-api/routers/inventory_images.py`; the original paths remain mounted through the existing ISUD router.
- Centralized the upload directory and legacy upload-path resolver in `staff-api/file_storage.py`, shared by generic document deletion and the image router.
- Added image route method/path checks and focused tests for tenant scoping, uploads, updates/deletes, and database-backed image responses.
- Extracted the stock-adjustment POST endpoint and write-permission guard to `staff-api/routers/inventory_stock_adjustments.py`; the GET endpoint remains in `isud.py` to reuse its generic permission resolver without duplicating authorization logic.
- Preserved compatibility imports in `isud.py` and added a regression check for both existing adjustment methods and paths.
- Kept a session-based compatibility entry point in `staff-api/inventory_sales.py` under the existing `isud._consume_sale_transaction_inventory` name for checkout and webhook call sites; persistence details now sit behind the infrastructure adapter.
- Completed the deeper sale-consumption separation: `staff-api/domain/sale_inventory_consumption.py` plans deductions without persistence imports, `staff-api/application/sale_inventory_consumption.py` coordinates the use case through a small repository protocol, and `staff-api/infrastructure/sale_inventory_consumption.py` performs SQLModel/FIFO/feature-option persistence. The root `staff-api/inventory_sales.py` keeps the legacy session-based entry point; caller-owned commit/rollback behavior is unchanged.
- Moved the dedicated document file endpoints out of `staff-api/main.py` into `staff-api/routers/document_files.py`; the router is mounted at the same `/api/v1/documents/...` paths and uses the shared upload-path resolver. Generic ISUD document create/delete special cases remain open.
- Added `staff-api/infrastructure/document_storage.py` for shared document disk and blob operations; both dedicated document routes and generic ISUD now use it for storage side effects. Generic ISUD still constructs document records and owns cascade handling.
- Extracted stock-adjustment validation and inventory-type/quantity rules into `staff-api/domain/inventory_adjustments.py`; the router now maps domain errors to the existing HTTP status codes and messages.
- Extended tests for positive and negative adjustments, tenant-scoped inventory lookup, cost fallback, transaction rollback, upload-path compatibility, and year-over-year demand weighting.
- During the quality pass, confirmed the new stock-adjustment domain module has no framework or persistence imports and removed a redundant identical import fallback from the replenishment orchestration module.
- Confirmed application/domain imports do not depend on FastAPI, SQLModel, or SQLAlchemy.
- These are incremental slices, not completion of the full SOLID migration.

## Deferred and not-yet-completed work

The items below remain open. They have not been marked complete or treated as failed implementations.

- [ ] Complete Phase 0 workflow, database-owner, API-contract, and permission inventory; add/identify the full baseline regression set for documents and client orders as well as the existing inventory, sales, auth, and scheduling tests.
- [ ] Complete the broader Phase 1 extraction: separate the scheduled worker entry from API startup and verify the worker-level behavior end-to-end.
- [ ] Complete Phase 2 decomposition of the remaining `isud.py` responsibilities, including sale inventory consumption, document workflows, generic CRUD, serialization, and permission behavior.
- [ ] Complete Phase 3 migration ownership, controlled deployment migration, and recovery validation across services sharing PostgreSQL.
- [ ] Complete Phase 4 multi-process job coordination, durable shared upload storage, and measured database connection budgeting.
- [ ] Complete Phase 5 domain-by-domain modularization across staff/client/company services, architecture enforcement, CI checks, and contributor documentation.
- [ ] Complete Phase 6 measurable scale targets, load tests, multi-instance verification, and rehearsed backup/restore and rollback.

## Retry log for blocked validation

The user's instruction is to retry incomplete work once, then leave unresolved items listed with their evidence. This execution performed the available second attempt for the validation blocker:

| Item | First attempt | Second attempt | Outcome |
|---|---|---|---|
| Run backend regression tests | System Python 3.15 lacked project test dependencies; installing pinned requirements failed because the pinned psycopg binary has no Python 3.15 build. | Created an isolated Python 3.11 environment and installed the declared staff-api requirements plus pytest. Focused test collection then required test-only `DATABASE_URL` and `SECRET_KEY` values, which were supplied without connecting to a real database. | Resolved for targeted tests. No project dependency manifest was changed. |
| Full staff-api suite | Full run: 112 passed, 5 failed in `tests/test_attendance_clock.py`; failures are `IndexError` from the test fake exhausting its result list inside `routers/auth.py` attendance queries. | Reran `tests/test_attendance_clock.py` independently: the same five tests failed with the same fake-session result exhaustion. No attendance files were changed in this refactor. | Left open; unrelated to the inventory slice. Do not conceal or attribute these failures to the new policy code. |

### Remaining limitations after retry

- The latest full suite is not green: 160 passed and the same five attendance-clock tests failed because their fake session exhausts its result list inside `routers/auth.py`. These failures are unrelated to the inventory/document refactors and were reproduced across full-suite runs.
- The full roadmap remains incomplete; the unchecked phase tasks are outstanding implementation work, not validated deliverables.
- Production database connectivity, migration execution, uploads, scheduled execution, and multi-instance behavior were not exercised in this environment.

## Pause / handoff state

- Updated 2026-12-07 on branch `Document-Management`; the user is pausing refactoring while preparing a production push and plans to resume later.
- The refactoring changes are still uncommitted in the worktree. They include updates to `staff-api/main.py`, `staff-api/routers/isud.py`, `staff-api/inventory_replenishment.py`, and `staff-api/tests/test_inventory_workflows.py`, plus new roadmap, application/domain/infrastructure modules, routers, and focused tests.
- No commit, push, production deployment, or migration was performed by the assistant.
- Latest complete staff-api suite: 160 passed, 5 failed in the known attendance-clock fake-session tests. Focused inventory, sales, storage, and document suites passed; see the progress log above.
- On resumption, re-check the branch and worktree first to account for the user's production work. Continue with extracting document metadata creation and dependent-record handling from generic ISUD CRUD; do not assume the deployed tree matches this uncommitted workspace.

## Architecture evidence and initial hotspots

These are starting points for investigation, not a complete audit or a mandate to rewrite every listed file.

- `staff-api/routers/isud.py` combines generic entity access with multiple domain concerns.
- `staff-api/main.py` combines application setup and router registration with document operations and scheduler lifecycle.
- `staff-api/database.py` contains a large custom schema-initialization/migration sequence.
- `staff-api/models.py` contains many persistence models and should be divided by domain only as part of safe, tested extractions.
- Staff and client APIs share a PostgreSQL database; migration ownership and connection budgets must be explicit.
- The production setup currently runs one Uvicorn process per API behind Nginx; plan/test worker and instance behavior before scaling out.
- Staff API uploads use host-local storage paths; multi-instance access and recovery need a durable storage design.

## How to maintain this checklist

1. The user has authorized refactoring; continue with one small, independently validated item at a time.
2. Work on one small item or vertical slice at a time; update this document in the same change.
3. Check an item only when its listed validation and done criteria pass.
4. Record the test/build command and meaningful result in the progress log; include failures and approved exceptions honestly.
5. If an item reveals a new risk or a scope change, stop that item, document the finding, and obtain approval where needed.
6. Keep this roadmap current: revise acceptance criteria when evidence warrants it, and record why rather than silently weakening them.
