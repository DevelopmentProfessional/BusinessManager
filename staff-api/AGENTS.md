# Backend Agent Instructions

## Scope
These instructions apply to staff-api/.

## Search Order
1. Start with staff-api/routers/ for endpoint and behavior changes.
2. Check staff-api/models.py for schema and shared data shape changes.
3. Check staff-api/database.py for schema setup and migrations.
4. Check staff-api/migrations/ only when a schema change clearly requires it.

## Avoid By Default
- staff-api/uploads/
- Shared/scripts/ unless the task explicitly involves standalone scripts
- deleted, seeded, generated, or legacy helper scripts unless the user asks for them

## Cross-App Impact
- If an API contract, shared workflow, auth rule, or data shape changes here, evaluate whether staff-portal/, client-portal/, and client-api/ also need updates.

## Validation
- For staff-api-only changes, validate the smallest affected surface first.