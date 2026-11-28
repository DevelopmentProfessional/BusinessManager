# Company Creation Portal

## Overview

Company Creation is an external-facing React administration portal for creating companies,
reviewing registrations, managing company logins, and inspecting company-scoped processing
errors. The portal requires Company Creation administrator authentication before either
management or logging content can be opened.

## Architecture

### Backend
- **File**: `backend/routers/company_registration.py`
- **Endpoints**:
  - `POST /api/v1/company-registration/register` — Create new company + admin user
  - `GET /api/v1/company-registration/status` — Check database connectivity
  - `GET /api/v1/company-registration/companies` — List all registered companies

### Frontend
- **Directory**: `CompanyCreation/src`
- **Routes**:
  - `/login` — authenticated entry point
  - `/` — Company Management
  - `/logs` — Company Logging
- **Features**:
  - Company creation and approval
  - Company user credential management
  - Company-scoped diagnostic logging
  - Shared design tokens from `frontend/src/index.css`
  - Protected navigation and sign-out

## How to Use

### Local Testing

1. **Start the backend** (includes company registration endpoints):
   ```bash
   cd backend
   python main.py
   ```

2. **Start the Company Creation frontend**:
   ```bash
   cd CompanyCreation
   npm run dev
   ```

3. **Access the portal**:
   ```
   http://localhost:5175/login
   ```

### Production Deployment

The `Deploy Company Creation` GitHub Actions workflow builds the portal and uploads
`CompanyCreation/dist` to its S3 bucket, then invalidates its CloudFront distribution.
It runs on pushes to `main` or `Document-Management` when either of these changes:

- `CompanyCreation/**`
- `frontend/src/index.css` (the shared stylesheet imported by the portal)

The workflow requires these GitHub repository variables:

- `COMPANY_CREATION_BUCKET`
- `COMPANY_CREATION_CLOUDFRONT_DIST_ID`
- `VITE_API_URL` (optional; defaults to `https://api.vadpivi.com/api/v1`)

It uses the existing `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` repository secrets.

## API Integration

All requests flow through the main backend API:

```
Client (JSX) → Backend API → Database
```

### Example Request

Management endpoints require the Company Creation administrator's Basic Authentication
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

Registration uses existing backend models:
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

The `CompanyCreation/` folder now contains only:
- `requirements.txt` — Python dependencies for the retired standalone server
- `app.py` — Retired standalone FastAPI server
- `create_company.py` — Retired standalone script

These files are retained for reference and are not used by the production portal.

## Migration Notes

- ✅ Database connection now goes through main backend (no direct DB access from frontend)
- ✅ All validation happens on backend
- ✅ Single database transaction per registration
- ✅ Proper error handling and rollback
- ✅ Responsive React UI with real-time status

## Troubleshooting

### "Database unreachable" message

The backend needs to be running and connected to the database.

**Solution**: Start the backend API first:
```bash
cd backend
python main.py
```

### 409 Conflict error during registration

Company ID already exists in the database.

**Solution**: Use a different, unique company ID.

### 500 Internal Server Error

Check backend logs for details. Common causes:
- Database connection issues
- Invalid enum type for user role
- Missing database tables

**Solution**: Ensure backend migrations have run:
```bash
cd backend
python init_database.py
```
