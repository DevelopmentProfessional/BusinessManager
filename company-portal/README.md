# Company Manager

## Overview

Company Manager is an external-facing React administration portal for creating companies,
reviewing registrations, managing company logins, and inspecting company-scoped processing
errors. The portal requires Company Manager administrator authentication before either
management or logging content can be opened.

## Architecture

### Backend
- **File**: `staff-api/routers/company_registration.py`
- **Endpoints**:
  - `POST /api/v1/company-registration/register` — Create new company + admin user
  - `GET /api/v1/company-registration/status` — Check database connectivity
  - `GET /api/v1/company-registration/companies` — List all registered companies

### Frontend
- **Directory**: `company-portal/src`
- **Routes**:
  - `/login` — authenticated entry point
  - `/` — Company Management
  - `/logs` — Company Logging
- **Features**:
  - Company creation and approval
  - Company user credential management
  - Company-scoped diagnostic logging
  - Shared design system and design tokens from `Shared/index.css`
  - Persistent light/dark mode preference from the Settings modal
  - Protected navigation and sign-out

## How to Use

### Local Testing

1. **Start the staff-api** (includes company registration endpoints):
   ```bash
   cd staff-api
   python main.py
   ```

2. **Start the Company Manager frontend**:
   ```bash
   cd company-portal
   npm run dev
   ```

3. **Access the portal**:
   ```
   http://localhost:5175/login
   ```

To run the local portal against the remote production API instead of the local
staff-api, set the API URL before starting Vite:

```powershell
$env:VITE_API_URL="https://api.vadpivi.com/api/v1"
npm run dev
```

This repository includes an ignored `company-portal/.env.local` default for
that remote-API workflow, so a normal `npm run dev` uses the production API
unless you override `VITE_API_URL` in the shell. To use a local staff-api instead:

```powershell
$env:VITE_API_URL="http://localhost:8000/api/v1"
npm run dev
```

The remote API still requires valid Company Manager administrator credentials.
The API authentication and authorization checks, not the frontend origin, protect
production data. Never place production credentials in source files or commit
them to the repository.

### Production Deployment

The `Deploy Company Manager` GitHub Actions workflow builds the portal and uploads
`company-portal/dist` to its S3 bucket, then invalidates its CloudFront distribution.
It runs on pushes to `main` or `Document-Management` when either of these changes:

- `company-portal/**`
- `Shared/**` (the shared components and stylesheet imported by the portal)

The workflow requires these GitHub repository variables:

- `COMPANY_CREATION_BUCKET`
- `COMPANY_CREATION_CLOUDFRONT_DIST_ID`
- `VITE_API_URL` (optional; defaults to `https://api.vadpivi.com/api/v1`)

It uses the existing `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` repository secrets.

## API Integration

All requests flow through the main staff-api API:

```
Client (JSX) → Backend API → Database
```

### Example Request

Management endpoints require the Company Manager administrator's Basic Authentication
header. Do not hard-code credentials in frontend source or commit them to the repository.

```javascript
const response = await fetch('/api/v1/company-registration/register', {
  method: 'POST',
  headers: {
    'Content-Type': 'application/json',
    'Authorization': `Basic ${base64AdminCredentials}`,
    'X-Company-Creation-Diagnostics': 'true'
  },
  body: JSON.stringify({
    company_id: 'ACME-CORP',
    company_name: 'Acme Corporation',
    admin_username: 'admin',
    admin_password: 'secure_password',
    admin_first_name: 'John',
    admin_last_name: 'Doe',
    admin_email: 'john@acme.com'
  })
});
```

## Database Models

Registration uses existing staff-api models:
- `Company` — stores company metadata
- `User` — stores admin user credentials and role

Automatic features:
- Admin user role set to "ADMIN" (uppercase)
- Company ID normalized to uppercase
- Timestamps auto-set on creation

## Validation

### Company ID
- Must be uppercase letters, numbers, hyphens, underscores
- Must be unique
- Max 50 characters

### Admin Account
- Username required
- Password minimum 6 characters
- Passwords must match
- Email optional

### Company Name
- Required
- No length restrictions

## Legacy Files

The retired standalone server files are kept under `company-api/legacy/`:
- `requirements.txt` — Python dependencies for the retired standalone server
- `app.py` — Retired standalone FastAPI server
- `create_company.py` — Retired standalone script

These files are retained for reference and are not used by the production portal.

## Migration Notes

- ✅ Database connection now goes through main staff-api (no direct DB access from frontend)
- ✅ All validation happens on staff-api
- ✅ Single database transaction per registration
- ✅ Proper error handling and rollback
- ✅ Responsive React UI with real-time status

## Troubleshooting

### "Database unreachable" message

The staff-api needs to be running and connected to the database.

**Solution**: Start the staff-api API first:
```bash
cd staff-api
python main.py
```

### 409 Conflict error during registration

Company ID already exists in the database.

**Solution**: Use a different, unique company ID.

### 500 Internal Server Error

Check staff-api logs for details. Common causes:
- Database connection issues
- Invalid enum type for user role
- Missing database tables

**Solution**: Ensure staff-api migrations have run:
```bash
cd staff-api
python init_database.py
```
