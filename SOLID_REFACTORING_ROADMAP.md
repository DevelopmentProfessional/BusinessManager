# SOLID Refactoring Roadmap

## Purpose and status

This document is the working reference and completion checklist for moving BusinessManager from its current structure toward a maintainable, testable architecture that applies SOLID principles where they provide practical value.

**Current status:** Refactoring authorized on 2026-12-07. Inventory demand estimation, image routing, stock-adjustment rules, sale stock-consumption, and document file/lifecycle workflows now have more focused boundaries. The broader roadmap remains in progress.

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

### Adding a backend workflow

1. Keep the route responsible for HTTP input, permission checks, and mapping domain/application errors to the existing response contract.
2. Put framework-independent validation and business decisions in `domain/`.
3. Coordinate the use case through a small protocol in `application/`; it must not import route, model, or infrastructure modules.
4. Implement SQLModel, file, and provider operations in `infrastructure/`.
5. Compose the adapter at the route or worker boundary and keep transaction ownership explicit.
6. Add domain/application tests with fakes, then adapter and route-contract tests for persistence and HTTP behavior.

### Staff API local checks

From `staff-api/`, install `requirements-dev.txt`, then run:

```text
python -m pytest -q
python -m ruff check domain application infrastructure worker.py
python -m ruff format --check domain application infrastructure worker.py
```

The test suite requires test-only `DATABASE_URL` and `SECRET_KEY` values because importing the API validates its configuration. CI supplies local placeholder values and does not connect to a database.

Alembic configuration is in `staff-api/alembic.ini`. No revision baseline exists yet; do not run `upgrade head` or remove startup schema initialization until an existing schema has been compared with the model metadata and baseline migration.

## Work plan and completion checklist

Phases are ordered dependencies. A phase may be marked complete only after all its checklist items and acceptance checks pass. Record commands, test names, and any approved deviations in the progress log.

### Phase 0 — Baseline and safety net

- [ ] Inventory the highest-value user workflows and their current routes, data changes, integrations, and affected portals.
- [ ] Map database tables to their owning API/service, including tables shared by staff and client APIs.
- [x] Identify existing tests, validation commands, deployment steps, and known behavior that must remain unchanged. The staff API has focused workflow tests and a passing full suite; the root build runs the strict button audit and staff-portal build, and `setup_server.sh` defines the production API deployment.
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
- [x] Move scheduled inventory replenishment out of API startup into a dedicated worker entry point with a systemd service and API-readiness gate.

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
- [x] Extract document/file workflows from generic entity operations into focused application and infrastructure capabilities.
- [ ] Separate generic CRUD behavior from special-case entity business rules; retain generic behavior only where it is genuinely shared.
- [x] Move protected contact-verification fields and email-change invalidation into a pure domain policy while preserving the generic CRUD model guards and compatibility helpers.
- [x] Extract generic CRUD table-to-permission-page resolution into a pure policy; preserve cross-workflow read scope and the router compatibility helper.
- [x] Move Stripe mode/credential selection, webhook-secret ordering, and checkout-origin allowlisting into tested pure policies while retaining the existing router helpers.
- [x] Extract inventory cost-type normalization and purchase-unit validation into a pure domain policy; preserve generic CRUD validation messages and input normalization.
- [x] Extract inventory creation and stock-threshold precision rules into a pure domain policy while preserving the existing HTTP 400 details.
- [x] Move asset-unit payload validation and normalization into a pure domain policy; preserve the exported state set and generic CRUD HTTP error details.
- [x] Delegate asset-unit company validation and initial unit persistence to an application workflow and SQLModel repository, leaving transaction ownership with generic CRUD.
- [x] Delegate supplier-product input rules and preferred-link persistence to domain, application, and infrastructure boundaries while preserving tenant checks and HTTP responses.
- [x] Delegate service-backed membership synchronization to a use case and SQLModel repository, preserving caller-owned transactions.
- [x] Delegate client-membership reconciliation to an application workflow and SQLModel repository; preserve tenant-scoped lookups, ignored invalid IDs, and route transaction ownership.
- [x] Move sale checkout-session orchestration and Stripe SDK session creation behind application and infrastructure boundaries while retaining the generic CRUD compatibility helper and response shape.
- [x] Move Stripe sale-payment event parsing, state transitions, and transaction orchestration into domain/application/infrastructure boundaries while preserving receipt, schedule, inventory, and HTTP behavior.
- [x] Move schedule-status side-effect orchestration into an application use case with an adapter for existing appointment inventory operations.
- [x] Move Stripe webhook signature verification and secret lookup into an infrastructure adapter while preserving endpoint error details and event order.
- [x] Move generic CRUD foreign-key cleanup and nullification into a SQLModel cascade adapter while keeping document lifecycle policy in its application workflow.
- [x] Move shared read-schema mapping and response/undo serialization into a focused module while preserving compatibility imports.
- [x] Keep the extracted image endpoint paths, methods, upload constraints, and company access checks unchanged.
- [x] Add focused route-contract and inventory-image tests for URL creation, uploads, update/delete, response bytes, and cross-company access.
- [x] Move dedicated document file, editing, signing, OnlyOffice, and assignment routes from `staff-api/main.py` into `staff-api/routers/document_files.py` while preserving existing paths and methods.
- [x] Route document file writes, blob add/upsert, and deletion from both dedicated endpoints and generic ISUD through `staff-api/infrastructure/document_storage.py`.
- [x] Move document upload metadata preparation and document-owned dependent-record cleanup into an application workflow, leaving transaction ownership with the caller.
- [x] Keep shared model construction, metadata commits, undo recording, and response serialization in generic CRUD; delegate document-specific file metadata and relationship policy.
- [x] Centralize the post-metadata document blob transaction for both upload paths; preserve route-specific responses and legacy ISUD undo, and log blob database failures without including file contents.
- [x] Extract undo-history filtering and retention orchestration into an application workflow with a SQLModel repository adapter; preserve the generic ISUD compatibility helper.
- [x] Extract latest-action undo execution into an application workflow and SQLModel adapter; preserve feature-bundle restoration, generic insert/update/delete behavior, company checks, and API responses.
- [ ] Remove remaining duplicated logic only after equivalent behavior is covered by tests.

**Validation / done criteria**

- Regression tests cover inventory adjustments, sale finalization/stock consumption, document operations, and permission enforcement.
- Existing portal workflows work against the unchanged API contract.
- Each extracted route primarily handles HTTP concerns and delegates business decisions.
- Domain workflows can be tested independently of FastAPI and the live database.
- No migration or destructive data change is introduced as a side effect of moving code.

### Phase 3 — Reduce startup and schema-change coupling

- [ ] Inventory all schema creation, custom migrations, seed operations, and startup hooks across staff, client, and company services.
- [x] Select Alembic as the versioned migration tool and the staff API migration package as the canonical shared-schema owner (user confirmed 2026-12-09).
- [ ] Establish and validate an Alembic baseline/revision chain for the existing shared PostgreSQL schema.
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

- [x] Move scheduled work out of ordinary API process lifecycle into an explicit worker or scheduler boundary.
- [x] Ensure only one execution of a scheduled job is active across multiple processes/instances, using a reliable coordination mechanism.
- [ ] Make jobs safe to retry; define idempotency, locking, failure reporting, and operational visibility.
- [x] Inventory files currently written to instance-local disk and identify retention, access, and recovery requirements.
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
- [x] Add automated checks for forbidden imports/dependencies between domain, application, and outer layers.
- [x] Add a CI gate for the full staff API test suite, client API policy tests, and architecture checks before deployment.
- [x] Add Ruff lint/format CI checks for staff API domain, application, infrastructure, and worker modules.
- [x] Verify staff/client/company portal builds are part of their deployment workflows; the staff build also runs the strict button audit. Configure AWS credentials only after each build succeeds.
- [ ] Establish a frontend ESLint baseline before making lint errors a blocking deployment gate.
- [x] Update developer documentation with module ownership, dependency rules, local test commands, and how to add a new workflow.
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
| 2026-12-08 | Phase 2: document lifecycle use cases | Added application workflows for preparing uploaded-document metadata and ordering document-dependent cleanup. Added a SQLModel adapter that deletes the document blob, assignments, and schedule links while detaching chat messages; generic CRUD retains shared entity construction, undo/serialization, and transaction ownership. | Document route/storage/lifecycle tests: 13 passed, including multipart ISUD creation and dependent-record cleanup. | Complete; document-specific behavior delegated |
| 2026-12-08 | Phase 2: generic serializer extraction | Moved the read-schema map, entity/collection serializers, batched client serialization, and undo-row JSON serialization into `routers/isud_serialization.py`; re-exported the legacy helper names from `isud.py` so existing handlers and test hooks remain compatible. | Serializer/document/task regression tests: 17 passed. Full staff suite: 165 passed, 5 known attendance-clock failures. | Partial; serialization boundary improved |
| 2026-12-08 | Phase 2: document upload transaction boundary | Both upload routes now delegate the separate blob commit and rollback to document storage. Metadata construction, legacy ISUD undo, and response serialization retain their existing order. A blob database failure still preserves the upload response and now emits a warning without logging file data. | Staff API `python -m pytest -q tests/test_document_file_routes.py tests/test_document_lifecycle.py tests/test_document_storage.py tests/test_isud_serialization.py tests/test_product_feature_import_undo.py`: 19 passed. `compileall` and `git diff --check` passed. | Complete for this slice; broader CRUD decomposition remains |
| 2026-12-08 | Phase 2: undo history boundary | Moved the excluded-table rule, ten-action retention policy, and failure logging into an application workflow; moved SQLModel insert/flush/pruning into an infrastructure adapter. Kept `isud._record_undo_action` as a compatibility adapter for existing CRUD call sites and tests. | Focused undo/document/serialization/task regressions: 28 passed. Python compilation and `git diff --check` passed. | Complete for undo recording; undo execution and remaining generic CRUD remain |
| 2026-12-09 | Phase 2: undo execution boundary | Moved latest-action lookup, undo orchestration, response decisions, and transaction error handling into an application workflow. Added a SQLModel adapter for feature-bundle restoration and generic insert/update/delete persistence; kept the `/undo` route as a compatibility entry point and preserved its responses and company check. | Staff API `python -m pytest -q tests/test_undo_actions.py tests/test_product_feature_import_undo.py`: 11 passed. Targeted `compileall` and `git diff --check` passed. | Complete for undo execution; generic CRUD decomposition remains |
| 2026-12-09 | Phase 2: contact verification policy | Moved protected verification-field stripping and normalized email-change invalidation into a dependency-free domain policy. Kept the `Client`/`Supplier` guards and compatibility helpers in `isud.py`; added policy and guard regression tests. | Staff API `python -m pytest -q tests/test_contact_verification.py tests/test_service_task_automation.py`: 10 passed. Targeted `compileall` and `git diff --check` passed. | Complete for contact verification policy; generic CRUD decomposition remains |
| 2026-12-09 | Phase 2: inventory purchase policy | Moved cost-type alias normalization, optional purchase-date initialization, and purchase-unit validation into a dependency-free domain policy. Kept compatibility helpers in `isud.py` and mapped policy errors to the existing HTTP 400 details. | Staff API `python -m pytest -q tests/test_inventory_purchase.py tests/test_inventory_workflows.py`: 23 passed. Targeted `compileall` and `git diff --check` passed. | Complete for inventory purchase normalization; broader inventory CRUD decomposition remains |
| 2026-12-09 | Phase 2: asset-unit payload policy | Moved asset-unit state validation, UUID normalization, and default payload shaping into a pure domain policy. `models.ASSET_UNIT_STATES` remains available as a compatibility re-export; company validation and persistence were subsequently delegated to application/infrastructure. | Staff API `python -m pytest -q tests/test_asset_unit_policy.py tests/test_inventory_workflows.py tests/test_inventory_purchase.py tests/test_product_feature_import_undo.py`: 34 passed. Targeted `compileall` and `git diff --check` passed. | Complete for payload policy |
| 2026-12-09 | Phase 2: asset-unit creation boundary | Moved default-unit orchestration and company membership validation into an application workflow with a SQLModel adapter for employee lookup, unit creation, and quantity synchronization. The generic CRUD route retains transaction ownership and the same HTTP 400 assignment error. | Staff API `python -m pytest -q tests/test_asset_unit_policy.py tests/test_asset_unit_creation.py tests/test_inventory_workflows.py tests/test_inventory_purchase.py tests/test_product_feature_import_undo.py`: 38 passed. Targeted `compileall` and `git diff --check` passed. | Complete for initial asset-unit creation; inventory CRUD decomposition remains |
| 2026-12-09 | Phase 1/4: scheduled worker boundary | Moved the hourly replenishment scheduler from API startup to `staff-api/worker.py`. Added a readiness check against the local staff API health endpoint and a systemd worker unit in `setup_server.sh`; API startup no longer owns scheduler lifecycle. The deployment script is updated but has not been applied to EC2. Rollback: stop/disable `staff-api-worker.service` and redeploy the previous API version that ran the scheduler in-process. | Staff API `python -m pytest -q tests/test_replenishment_worker.py tests/test_inventory_replenishment.py tests/test_inventory_replenishment_application.py tests/test_inventory_replenishment_policy.py`: 12 passed. `compileall`, `bash -n setup_server.sh`, and `git diff --check` passed. | Worker boundary complete; advisory lock added; production verification remains |
| 2026-12-09 | Phase 4: shared worker lock | Added a PostgreSQL session-level advisory lock around scheduled replenishment. The lock is held on a dedicated connection while the job session runs; the worker skips if another process owns it and invalidates the connection if release fails. | `tests/test_job_locks.py`, `tests/test_replenishment_worker.py`, and replenishment regressions: 17 passed. Ruff and targeted compilation passed. No live PostgreSQL or multi-instance test was possible. | Lock implemented; safe retries and connection budgeting remain |
| 2026-12-09 | Phase 2: inventory quantity policy | Moved non-resource creation precision and update threshold validation into a pure domain policy. Kept the generic route adapters and existing HTTP 400 messages; did not broaden validation to the separate filtered update endpoint. | Combined staff API inventory/worker regression set: 58 passed. Targeted `compileall`, `bash -n setup_server.sh`, and `git diff --check` passed. | Complete for the extracted quantity rules |
| 2026-12-09 | Phase 0/5: backend baseline and architecture gate | Updated the attendance test fake to include the company subscription lookup result required by current permission checks. Added AST-based domain/application import-boundary tests and a full staff API test job required by the deployment workflow before deployment credentials/actions. | Full staff API suite: 223 passed, 6 existing deprecation warnings. Workflow YAML parsed with `js-yaml`; `git diff --check` passed. | Baseline green; backend test/architecture CI gate added |
| 2026-12-09 | Phase 2/5: generic CRUD permission policy | Moved table-name normalization and cross-workflow permission-page resolution to `domain/crud_permissions.py`; kept `_resolve_permission_pages` as a compatibility wrapper in `isud.py`. Added direct policy tests alongside the existing authorization regression tests. | `tests/test_crud_permission_policy.py`, `tests/test_auth_permissions.py`, and `tests/test_architecture_rules.py`: 23 passed. Targeted `compileall` and `git diff --check` passed. | Complete for permission-page resolution; generic CRUD guards remain in the router |
| 2026-12-09 | Phase 2: Stripe configuration policy | Moved Stripe mode/legacy credential selection, webhook-secret candidate ordering, and checkout-origin allowlisting into `domain/stripe_payments.py`. Existing `isud.py` helpers preserve query/return shapes. Secret fields are omitted from the policy object's repr. | `tests/test_stripe_payment_policy.py`, `tests/test_schedule_payment_idempotency.py`, `tests/test_auth_permissions.py`, and `tests/test_architecture_rules.py`: 30 passed. Targeted `compileall` and `git diff --check` passed. | Complete for settings and URL policies |
| 2026-12-09 | Phase 2: Stripe checkout boundary | Moved checkout eligibility, amount/URL payload construction, and session response mapping into `application/sale_checkout.py`; added SQLModel settings and Stripe SDK adapters. Kept the ISUD helper signature and let the existing CRUD route retain transaction ownership. | `tests/test_sale_checkout.py`, `tests/test_stripe_payment_policy.py`, and `tests/test_schedule_payment_idempotency.py`: 12 passed. `ruff check`, `ruff format --check`, and targeted `compileall` passed. | Complete for checkout-session creation; webhook orchestration remains |
| 2026-12-09 | Phase 2: Stripe webhook verification adapter | Moved settings lookup, secret-candidate selection, and SDK event verification to `infrastructure/stripe_webhooks.py`; kept the ISUD wrapper mapping missing/invalid signatures to existing HTTP 400 details. | `tests/test_stripe_webhooks.py`, `tests/test_stripe_payment_policy.py`, and `tests/test_sale_checkout.py`: 13 passed. Ruff and targeted compilation passed. | Complete for signature verification |
| 2026-12-09 | Phase 2: sale payment webhook workflow | Moved event-to-sale parsing into `domain/sale_payment_events.py`, payment state/transaction coordination into `application/sale_payment_webhooks.py`, and session operations/callback ports into an infrastructure adapter. The route retains its path, signature verification, response, and legacy receipt/inventory adapters. | `tests/test_sale_payment_webhook.py`, checkout, webhook verification, and sale inventory regressions: 10 passed. Ruff and targeted compilation passed. | Complete for successful payment event workflow; production Stripe events not exercised |
| 2026-12-09 | Phase 2: schedule execution workflow | Moved status-based reserve/release/consume decisions into an application workflow and wrapped existing appointment inventory functions in an adapter. Preserved warning responses and request transaction ownership. | `tests/test_schedule_execution.py`, `tests/test_service_task_automation.py`, `tests/test_schedule_payment_idempotency.py`, and `tests/test_inventory_workflows.py`: 24 passed. Ruff checks passed. | Complete for schedule execution orchestration |
| 2026-12-09 | Phase 2: generic cascade persistence boundary | Moved non-document dependent-row deletion/nullification from the ISUD router into `infrastructure/cascade_deletions.py`; kept the document application workflow and existing router helper contract. | `tests/test_entity_cascade_deletions.py`, `tests/test_document_lifecycle.py`, and `tests/test_document_file_routes.py`: 13 passed. Ruff and targeted compilation passed. | Complete for cascade persistence separation; table ownership inventory remains open |
| 2026-12-09 | Phase 2: supplier-product workflow | Moved supplier-product input validation into a domain policy, company validation into the application workflow, and preferred-link persistence into a SQLModel adapter. The ISUD compatibility helper retains HTTP 400/404 mapping and caller-owned transactions. | `tests/test_supplier_products.py` plus inventory, permission, and architecture regressions: 58 passed. Targeted `compileall` and `git diff --check` passed. | Complete for supplier-product link workflow |
| 2026-12-09 | Phase 2: service membership workflow | Moved subscription billing-frequency policy to the domain, create/update/deactivate orchestration to the application, and membership persistence to an adapter. Existing generic CRUD helper and transaction boundary remain. | `tests/test_service_memberships.py`, `tests/test_service_task_automation.py`, and permission regressions: 37 passed. Targeted `compileall` and `git diff --check` passed. | Complete for service-backed membership synchronization |
| 2026-12-09 | Phase 2: client membership workflow | Moved requested/existing ID reconciliation and validity decisions into an application use case; moved company-scoped link queries and CRUD into an adapter. Preserved `None` as “leave unchanged” and silently ignored invalid membership IDs. | `tests/test_client_memberships.py`, `tests/test_service_memberships.py`, and permission regressions: 34 passed. Targeted `compileall` and `git diff --check` passed. | Complete for client-membership synchronization |
| 2026-12-09 | Full staff API suite after membership extraction | Ran the complete staff API suite with the same test-only database URL and signing key used by the new CI job. | 251 passed, 6 existing deprecation warnings. Full `compileall`, `bash -n setup_server.sh`, workflow YAML parsing, and `git diff --check` passed. | Green |
| 2026-12-09 | Full staff API suite after CRUD extractions | Ran the complete suite after adding Stripe, supplier-product, and service-membership policies/workflows. | 248 passed, 6 existing deprecation warnings. `compileall`, `bash -n setup_server.sh`, workflow YAML parsing, and `git diff --check` passed. | Green |
| 2026-12-09 | Full staff API suite after client-membership extraction | Ran the full suite after client-membership workflow extraction. | 251 passed, 6 existing deprecation warnings. Full `compileall`, setup script syntax, workflow YAML parsing, and `git diff --check` passed. | Green |
| 2026-12-09 | Full staff API suite after sales/schedule boundaries | Ran the complete suite after adding sale checkout, webhook verification, and schedule execution boundaries. | 261 passed, 6 existing deprecation warnings. Full `compileall`, Ruff lint/format, setup script syntax, all workflow YAML parsing, and `git diff --check` passed. | Green |
| 2026-12-09 | Phase 0: shared database topology | Compared SQLModel tables and startup wiring across staff, client, and company APIs. Confirmed client-side mirrors/new booking table and that company-api imports the staff database and company registration router. | Read-only table introspection and startup-path inspection; see the ownership evidence below. | Partial; table-level ownership and baseline reconciliation remain |
| 2026-12-09 | Phase 3: migration tool and owner selection | User selected Alembic with `staff-api/migrations` as the canonical owner for shared PostgreSQL schema changes; scope is repository-only. | Confirmed staff/client startup DDL and company-api reuse of the staff initializer. No production migration or deployment was attempted. | Direction selected; baseline needs representative schema verification |
| 2026-12-09 | Phase 3: Alembic scaffold | Added Alembic configuration, environment, revision template, and runtime dependency under the selected staff owner. Kept all existing startup DDL and custom migrations unchanged; no baseline revision was invented. | Alembic configuration test: 1 passed; `alembic heads` succeeds with no revisions. Ruff lint/format and targeted compilation passed. | Scaffold ready; baseline and migration conversion blocked on schema verification |
| 2026-12-09 | Phase 5: client order/booking policy slices | Extracted client payment-method normalization, webhook binding, checkout catalog resolution, paid-order inventory deduction, cancellation/refund calculations, and shared employee/asset-slot overlap policy into client-specific boundaries. Added tenant-scoped checkout tests and client inner-layer CI checks. | Client API policy, inventory, checkout-resolution, cancellation, and availability tests: 28 passed. Client Ruff lint/format and compile checks passed; cross-service architecture checks passed. | Complete for extracted policies; full booking/order webhook workflows remain |
| 2026-12-09 | Full staff/client suite after booking policy extraction | Reran the full staff suite and client test suite after the booking availability policy change. | Staff API: 263 passed, 6 existing deprecation warnings. Client API: 27 passed. Both API layers passed Ruff/compile checks; all workflow YAML and `setup_server.sh` syntax passed. | Green for current repository tests |
| 2026-12-09 | Full staff/client suite after cascade extraction | Reran both API suites after moving generic cascade persistence out of ISUD. | Staff API: 268 passed, 6 existing deprecation warnings. Client API: 28 passed. Both API Ruff/compile checks, all workflow YAML, `setup_server.sh`, and `git diff --check` passed. | Green |
| 2026-12-09 | Final repository-only verification | Reran both API suites after the PostgreSQL advisory lock, sale-payment webhook workflow, and client booking policy work. | Staff API: 273 passed, 6 existing deprecation warnings. Client API: 28 passed. Both Ruff/compile checks, `setup_server.sh`, all workflow YAML, and `git diff --check` passed. | Green |
| 2026-12-09 | Phase 4: local-file inventory | Traced document, profile-picture, inventory-image, logo, and client-portal hero-image reads/writes. Recorded local-disk exposure and current cleanup/fallback behavior below; no storage provider was selected or configured. | Static route, adapter, model, and deployment-script inspection; no files or production storage were changed. | Inventory complete; durable storage choice remains open |
| 2026-12-09 | Full staff API suite with Alembic scaffold | Reran the full backend suite after adding the Alembic configuration and test. | 262 passed, 6 existing deprecation warnings. Ruff, `compileall`, setup script syntax, workflow YAML parsing, and `git diff --check` passed. | Green; Alembic has no revisions yet |
| 2026-12-09 | Cross-service architecture and policy verification | Expanded the staff architecture test to scan both staff and client API inner layers; added client order inventory policy/use-case/adapter tests and a client API test/lint job. | Staff API suite: 262 passed. Client API tests: 13 passed. Client Ruff and compile checks passed; all deployment workflow YAML parsed. | Green for extracted client order slices |
| 2026-12-09 | Phase 5: staff API lint and format gate | Added `requirements-dev.txt` and Ruff configuration; the deployment workflow runs lint and format checks for architecture layers after the full backend suite. Added local workflow-contribution and validation instructions here. | `ruff check` passed; `ruff format --check` passed for 34 files; full staff API suite: 251 passed. | Complete for staff API architecture layers; frontend gate review remains |
| 2026-12-09 | Phase 5: portal build gates | Verified all three portal deployment workflows run their respective builds and moved AWS credential configuration after those builds; the staff build already runs the strict button audit. | All four deployment workflow YAML files parsed successfully. Repo-wide ESLint probe reports 1,899 errors and 1,100 warnings, so no new blocking frontend lint gate was added. | Build gates confirmed; ESLint baseline remediation remains |
| 2026-12-07 | Full staff API suite / attendance retry | Ran the complete suite and independently retried the attendance-clock file. | First full run: 112 passed, 5 failed; second full run: 120 passed, 5 failed; later runs: 137, 150, 155, 160, 163, then 165 passed with the same five attendance fake-session failures. | Incomplete; recorded |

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
- Moved the dedicated document file endpoints out of `staff-api/main.py` into `staff-api/routers/document_files.py`; the router is mounted at the same `/api/v1/documents/...` paths and uses the shared upload-path resolver. Generic ISUD retains only shared ORM construction, parent-delete transaction handling, undo, and response mapping; document-specific upload preparation and dependency cleanup are delegated.
- Added `staff-api/infrastructure/document_storage.py` for shared document disk and blob operations; both dedicated document routes and generic ISUD now use it for storage side effects. Generic ISUD still constructs document records and owns cascade handling.
- Added `staff-api/application/document_lifecycle.py` to prepare document upload metadata and coordinate owned relationship cleanup through a small repository protocol. The SQLModel adapter preserves the existing cleanup behavior; callers still own the transaction, document record construction, undo, and response mapping.
- Moved the generic read-schema map, client/inventory response special cases, collection serializers, and undo-row JSON conversion into `staff-api/routers/isud_serialization.py`. `isud.py` retains the previous helper names as compatibility aliases.
- Moved undo-history filtering, retention policy, and failure reporting into `staff-api/application/undo_actions.py`, with SQLModel persistence and pruning in `staff-api/infrastructure/undo_actions.py`; retained the router helper for compatibility.
- Moved latest-action selection and undo orchestration into `staff-api/application/undo_execution.py`; the SQLModel adapter handles feature-bundle restoration and generic row persistence. The existing `/undo` route now delegates to the workflow, with focused coverage for feature, insert, update, delete, missing-action, unknown-table, and rollback behavior.
- Moved the protected contact-verification field list and email-change invalidation rule into `staff-api/domain/contact_verification.py`; `isud.py` retains its existing `Client`/`Supplier` guards and helper names.
- Moved inventory cost-type normalization and purchase-unit validation into `staff-api/domain/inventory_purchase.py`; `isud.py` retains the call-compatible helpers and maps domain validation failures to the existing HTTP 400 contract.
- Moved inventory creation quantity precision and single-record update stock-threshold validation into `staff-api/domain/inventory_quantities.py`; existing route-specific behavior and error messages are preserved.
- Moved asset-unit payload validation and normalization into `staff-api/domain/asset_units.py`; the shared state set remains re-exported by `models.py`.
- Moved initial asset-unit orchestration into `staff-api/application/asset_units.py` and employee lookup/unit writes into `staff-api/infrastructure/asset_units.py`; ISUD retains the existing HTTP helper and transaction boundary.
- Moved scheduled replenishment into `staff-api/worker.py`; removed scheduler startup/shutdown from `staff-api/main.py` and added `staff-api-worker.service` to `setup_server.sh`, gated on `/health`.
- Added `staff-api/infrastructure/job_locks.py` with a PostgreSQL advisory lock for cross-process scheduled-job exclusion; a running worker uses one connection for the lock and another for the job session.
- Updated the attendance-clock fake session for the company entitlement query already performed by permission checks; all five previously failing attendance tests now pass without changing runtime behavior.
- Added `staff-api/tests/test_architecture_rules.py` to enforce domain/application import boundaries and made the staff API deployment workflow wait for the full backend suite.
- Added `staff-api/requirements-dev.txt` and `staff-api/ruff.toml`; the staff API CI gate checks Ruff linting and formatting for `domain/`, `application/`, `infrastructure/`, and `worker.py`.
- Added `client-api/domain/order_payments.py` with direct tests for payment-method and webhook binding rules; the backend deployment workflow now runs client policy tests and lints/formats that domain layer.
- Moved client-order stock deduction and its idempotency marker into `client-api/application/order_inventory.py` and `client-api/infrastructure/order_inventory.py`, preserving company-scoped inventory lookup and caller-owned transactions.
- Moved client checkout item parsing, quantity bounds, and catalog lookup into `client-api/application/order_checkout.py` and `client-api/infrastructure/order_catalog.py`; the router retains the same status/detail mapping.
- Added client checkout-resolution tests confirming server-side catalog values and company scoping before order creation.
- Moved soft-booking cancellation charges and locked-booking refund calculations into `client-api/domain/booking_cancellation.py`; Stripe refund execution and booking state writes remain in the router.
- Centralized strict interval overlap checks for client employee and asset availability in `client-api/domain/booking_availability.py`; SQL queries and soft/locked resource selection remain in the router.
- Moved client booking employee-slot overlap selection into `client-api/domain/booking_availability.py`; company-scoped schedule queries and soft/locked blocking filters remain in the router.
- Expanded the automated import-boundary test to cover both staff and client API `domain/` and `application/` modules.
- Confirmed staff/client/company portal builds execute before deployment and moved AWS credential setup after each build; staff build includes the strict button audit.
- Moved the generic CRUD table-to-permission-page policy into `staff-api/domain/crud_permissions.py` while retaining the existing router helper and authorization behavior.
- Moved Stripe settings selection, webhook-secret ordering, and checkout-origin validation into `staff-api/domain/stripe_payments.py`; the router retains its existing helper contracts and Stripe integration calls.
- Moved sale checkout-session orchestration into `staff-api/application/sale_checkout.py` and Stripe settings/session calls into `staff-api/infrastructure/stripe_checkout.py`; the existing generic insert helper remains a compatibility adapter.
- Moved Stripe webhook secret lookup/signature verification into `staff-api/infrastructure/stripe_webhooks.py`; event parsing and payment state coordination now use domain/application modules while receipt sending and stock consumption remain injected adapters.
- Moved schedule status side-effect decisions into `staff-api/application/schedule_execution.py`, delegating existing appointment inventory functions through `staff-api/infrastructure/schedule_execution.py`.
- Moved generic entity dependent-row cleanup into `staff-api/infrastructure/cascade_deletions.py`; the router keeps `_cascade_delete` as a compatibility adapter and delegates document cleanup through its application workflow.
- Added Alembic configuration and revision scaffolding under `staff-api/migrations/alembic`; the selected staff migration owner is recorded, but no baseline or startup behavior has been changed without schema verification.
- Moved supplier-product payload validation, company membership checks, and preferred-link persistence into `domain/supplier_products.py`, `application/supplier_products.py`, and `infrastructure/supplier_products.py`.
- Moved service-backed membership billing-frequency and synchronization into `domain/service_memberships.py`, `application/service_memberships.py`, and `infrastructure/service_memberships.py`.
- Moved client-membership list reconciliation into `application/client_memberships.py` and company-scoped link queries/writes into `infrastructure/client_memberships.py`; the ISUD wrapper retains transaction ownership.
- Extracted stock-adjustment validation and inventory-type/quantity rules into `staff-api/domain/inventory_adjustments.py`; the router now maps domain errors to the existing HTTP status codes and messages.
- Extended tests for positive and negative adjustments, tenant-scoped inventory lookup, cost fallback, transaction rollback, upload-path compatibility, and year-over-year demand weighting.
- During the quality pass, confirmed the new stock-adjustment domain module has no framework or persistence imports and removed a redundant identical import fallback from the replenishment orchestration module.
- Confirmed application/domain imports do not depend on FastAPI, SQLModel, or SQLAlchemy.
- These are incremental slices, not completion of the full SOLID migration.

## Deferred and not-yet-completed work

The items below remain open. They have not been marked complete or treated as failed implementations.

- [ ] Complete Phase 0 workflow, database-owner, API-contract, and permission inventory; add/identify the full baseline regression set for documents and client orders as well as the existing inventory, sales, auth, and scheduling tests.
- [x] Separate the scheduled worker entry from API startup and verify the scheduler/job behavior with isolated worker tests. Production scheduling remains unverified.
- [ ] Complete Phase 2 decomposition of the remaining `isud.py` responsibilities, including generic CRUD and permission behavior.
- [ ] Complete Phase 3 migration ownership, controlled deployment migration, and recovery validation across services sharing PostgreSQL.
- [ ] Complete Phase 4 multi-process job coordination, durable shared upload storage, and measured database connection budgeting.
- [ ] Complete Phase 5 domain-by-domain modularization across staff/client/company services, architecture enforcement, CI checks, and contributor documentation.
- [ ] Complete Phase 6 measurable scale targets, load tests, multi-instance verification, and rehearsed backup/restore and rollback.

## Retry log for blocked validation

The user's instruction is to retry incomplete work once, then leave unresolved items listed with their evidence. This execution performed the available second attempt for the validation blocker:

| Item | First attempt | Second attempt | Outcome |
|---|---|---|---|
| Run backend regression tests | System Python 3.15 lacked project test dependencies; installing pinned requirements failed because the pinned psycopg binary has no Python 3.15 build. | Created an isolated Python 3.11 environment and installed the declared staff-api requirements plus pytest. Focused test collection then required test-only `DATABASE_URL` and `SECRET_KEY` values, which were supplied without connecting to a real database. | Resolved for targeted tests. No project dependency manifest was changed. |
| Full staff-api suite | Earlier runs: 112 passed, 5 failed in `tests/test_attendance_clock.py`; the test fake omitted the company-subscription lookup consumed by permission checks. | Updated the fake session inputs to include unrestricted subscription results, then reran all staff API tests. | Resolved in tests only; full suite now passes with 262 tests. |

### Remaining limitations after retry

- The latest full staff API suite passes: 273 passed with six existing deprecation warnings; the client API suite passes 28 tests.
- The full roadmap remains incomplete; the unchecked phase tasks are outstanding implementation work, not validated deliverables.
- Production database connectivity, migration execution, uploads, scheduled execution, and multi-instance behavior were not exercised in this environment.

## Pause / resumption state

- The user paused for a production push on 2026-12-07 and resumed refactoring on 2026-12-08.
- At resumption the branch was `Document-Management`, the worktree was clean, and HEAD was merge commit `5cea255`. The user’s production changes were not overwritten.
- No commit, push, production deployment, or migration has been performed by the assistant.
- Current continuation has uncommitted document-lifecycle, serializer, undo-execution, contact-verification, inventory purchase/quantity, asset-unit, supplier-product, cascade-deletion, client/service-membership/order/booking, sale-checkout/webhook, schedule execution, scheduled-worker/advisory-lock, permission/Stripe-policy, architecture-test, backend CI/Ruff, portal workflow, and Alembic-scaffold changes. Latest validation is recorded in the progress log.
- The upload blob transaction, undo history, contact-verification policy, inventory policies, asset-unit workflows, and worker boundary now have focused boundaries. Continue with generic CRUD decomposition and repository-only architecture checks; stop before production-only decisions or verification.

## Architecture evidence and initial hotspots

These are starting points for investigation, not a complete audit or a mandate to rewrite every listed file.

- `staff-api/routers/isud.py` combines generic entity access with multiple domain concerns.
- `staff-api/main.py` combines application setup and router registration with document operations and scheduler lifecycle.
- `staff-api/database.py` contains a large custom schema-initialization/migration sequence.
- `staff-api/models.py` contains many persistence models and should be divided by domain only as part of safe, tested extractions.
- Staff and client APIs share a PostgreSQL database; migration ownership and connection budgets must be explicit.
- The production setup currently runs one Uvicorn process per API behind Nginx; plan/test worker and instance behavior before scaling out.
- Staff API uploads use host-local storage paths; multi-instance access and recovery need a durable storage design.

### Shared database ownership evidence (partial)

- `staff-api/models.py` defines the broad staff schema; `staff-api/database.py:create_db_and_tables()` calls `SQLModel.metadata.create_all()` and then its custom migration sequence.
- `client-api/models.py` mirrors 17 staff tables (`app_settings`, `asset_unit`, `client`, `client_cart_item`, `client_membership`, `client_order`, `client_order_item`, `company`, `inventory`, `inventoryimage`, `membership`, `schedule`, `service`, `service_asset`, `service_employee`, `service_resource`, and `user`) and additionally defines `client_booking`.
- `client-api/database.py:create_client_tables()` calls `SQLModel.metadata.create_all()` on those mirrors and runs client-specific `_ensure_*` schema changes, including changes to shared `client`, `user`, `inventory`, and `app_settings` tables.
- `staff-api/database.py` tracks schema marker `2026.11.29.3`, calls `SQLModel.metadata.create_all()`, and then runs a large custom migration/seed sequence.
- `company-api/main.py` adds `staff-api/` to `sys.path`, imports its `database` and `routers.company_registration`, and calls the staff `create_db_and_tables()` at startup; company-api has no independent model module.
- Therefore, schema DDL currently runs from both staff and client startup paths, while company-api invokes the staff path. The source of truth and release owner for shared-table migrations are not centrally enforced.
- User-selected direction: Alembic revisions owned by `staff-api/migrations`. No migration baseline is marked or applied until it is reconciled with a representative existing schema.
- No schema-only dump was available in the workspace; the existing database schema was not inspected or changed.

### File storage inventory

| Data | Current storage and access | Retention/recovery observations |
|---|---|---|
| Staff documents | Uploaded to `staff-api/uploads`; a `DocumentBlob` DB copy is attempted after metadata commit. Reads prefer disk and fall back to the DB blob, restoring the local copy when possible. | Disk copy is excluded from deployment bundles and allowed by systemd `ReadWritePaths`; instance loss still removes it. Document deletion removes the local file before the DB commit. No general retention/garbage-collection policy was found. |
| Staff profile pictures | Written to `staff-api/uploads`; the user row stores only a filename; downloads require the local file. | Replacing a picture removes the previous local file. User cascade deletion does not currently remove profile-picture files; no DB/S3 fallback or retention job was found. |
| Inventory images | New uploads store image bytes in PostgreSQL `inventoryimage.image_data`; the `db://` path is a marker. Reads support the DB bytes and legacy local-file paths. | New images survive instance replacement in PostgreSQL. Legacy disk-only images do not; deleting an image removes any local legacy file. |
| Company logos and client portal hero images | Binary data is stored in PostgreSQL company/app-settings fields; client API serves it directly. | Not dependent on local uploads; no object-storage adapter is present. |

No S3/object-storage integration for user-uploaded files was found in the APIs. The user deferred a new storage provider for now and confirmed the existing Document Management workflow is the intended surface. Bucket/access/retention choices remain open; no provider, staff-picture feature, or storage migration was implemented.

### Initial workflow map

| Workflow | Current API entry points | Data and integrations | Surfaces and regression coverage |
|---|---|---|---|
| Staff inventory and POS sales | Staff `POST /api/v1/isud/{table_name}`; sale inventory finalize/webhook helpers under `/api/v1/isud/sale_transaction/...` | Inventory, sale transactions/items, stock cost layers, Stripe; company-scoped | Staff portal; inventory workflow, sale inventory, payment idempotency, and policy tests |
| Staff scheduling and resource use | Generic schedule CRUD and schedule execution helpers under `/api/v1/isud` | Schedule, attendees, assets/resources, linked service tasks, inventory | Staff portal; service-task automation, payment idempotency, and schedule execution tests |
| Staff documents | Dedicated `/api/v1/documents/...` router plus generic ISUD document metadata | Document, blob, assignment, schedule links, local upload files, OnlyOffice | Staff portal; document route, lifecycle, storage, and serialization tests |
| Client cart/orders | `/api/client/cart` and `/api/client/orders` checkout/pay/webhook | Client cart/order/order-item, shared inventory and schedule/booking, Stripe | Client portal; 16 client policy/inventory/checkout-resolution tests |
| Client bookings | `/api/client/bookings` create/list/cancel/reschedule | ClientBooking plus shared Schedule and company-scoped service/client data | Client portal; no complete booking workflow test suite identified |
| Company registration/management | `/api/v1/register` and company-management routes shared from `staff-api/routers/company_registration.py` | Company, user, company scaffold/default data | Company portal; company-api composes staff schema/router code and has no separate models module |

This is an initial high-value workflow map, not a complete route-contract, permission, or table-owner inventory. Client booking, client order end-to-end flows, and company-registration regression/permission expectations remain to be mapped and tested.

## How to maintain this checklist

1. The user has authorized refactoring; continue with one small, independently validated item at a time.
2. Work on one small item or vertical slice at a time; update this document in the same change.
3. Check an item only when its listed validation and done criteria pass.
4. Record the test/build command and meaningful result in the progress log; include failures and approved exceptions honestly.
5. If an item reveals a new risk or a scope change, stop that item, document the finding, and obtain approval where needed.
6. Keep this roadmap current: revise acceptance criteria when evidence warrants it, and record why rather than silently weakening them.
