import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
STAFF_API_ROOT = PROJECT_ROOT / "staff-api"
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(STAFF_API_ROOT) not in sys.path:
    sys.path.insert(0, str(STAFF_API_ROOT))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from database import create_db_and_tables
from routers import company_registration

app = FastAPI(title="BusinessManager Company API", docs_url=None, redoc_url=None)

allowed_origins = [
    origin.strip()
    for origin in os.getenv(
        "ALLOWED_ORIGINS",
        "https://register.vadpivi.com,http://localhost:5175",
    ).split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(company_registration.router, prefix="/api/v1", tags=["company-management"])


@app.on_event("startup")
def ensure_database_ready() -> None:
    if os.getenv("SKIP_STARTUP_DB_BOOTSTRAP", "").strip().lower() not in {"1", "true", "yes", "on"}:
        create_db_and_tables()


@app.get("/health", include_in_schema=False)
def health() -> dict[str, str]:
    return {"status": "ok", "service": "company-api"}
