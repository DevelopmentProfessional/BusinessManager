# Frontend Agent Instructions

## Scope
These instructions apply to staff-portal/.

## Search Scope
- Stay inside staff-portal/src/ by default.
- Start with the active file when it is already in staff-portal/src/.
- Prefer staff-portal/src/pages/components/ before scanning many page files.
- Prefer staff-portal/src/services/ before scanning many UI files when behavior may come from API/state wiring.

## Avoid By Default
- staff-portal/public/ unless the task involves static assets, manifest, or icons
- staff-portal/index.html unless the task involves entry markup
- staff-portal/vite.config.js, staff-portal/postcss.config.js, staff-portal/tailwind.config.js unless the task is build/config related
- staff-portal/dist/ and staff-portal/dev-dist/

## Escalation
- If a fix or feature appears to require context outside staff-portal/src/, ask before expanding scope when that missing context is not explicit from the task.

## Validation
- Prefer npm run build from the repo root for frontend changes.