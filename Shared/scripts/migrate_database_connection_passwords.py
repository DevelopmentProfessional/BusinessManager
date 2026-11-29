"""Migrate legacy database connection passwords to Fernet encryption.

The command is intentionally dry-run by default. Run it with ``--apply`` only
after confirming the reported count and ensuring the current encryption key is
backed up in the protected runtime environment.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from dotenv import load_dotenv
from sqlmodel import Session, select

PROJECT_ROOT = Path(__file__).resolve().parents[2]
STAFF_API_ROOT = PROJECT_ROOT / "staff-api"
load_dotenv(STAFF_API_ROOT / ".env", override=True)
load_dotenv(STAFF_API_ROOT / ".security.env", override=True)
if str(STAFF_API_ROOT) not in sys.path:
    sys.path.insert(0, str(STAFF_API_ROOT))

from database import engine
from models import DatabaseConnection


def _get_fernet() -> Fernet:
    key = os.getenv("PAYMENT_DATA_ENCRYPTION_KEY", "").strip()
    if not key:
        raise RuntimeError("PAYMENT_DATA_ENCRYPTION_KEY is not configured.")
    try:
        return Fernet(key.encode())
    except (TypeError, ValueError) as exc:
        raise RuntimeError("PAYMENT_DATA_ENCRYPTION_KEY is invalid.") from exc


def _is_encrypted(value: str, fernet: Fernet) -> bool:
    try:
        fernet.decrypt(value.encode())
    except (InvalidToken, ValueError, TypeError):
        return False
    return True


def migrate(*, apply: bool) -> int:
    fernet = _get_fernet()
    migrated = 0

    with Session(engine) as session:
        connections = session.exec(select(DatabaseConnection)).all()
        for connection in connections:
            if not connection.password or _is_encrypted(connection.password, fernet):
                continue
            migrated += 1
            if apply:
                connection.password = fernet.encrypt(connection.password.encode()).decode()

        if apply and migrated:
            session.commit()

    action = "Migrated" if apply else "Would migrate"
    print(f"{action} {migrated} database connection password(s).")
    return migrated


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Encrypt legacy plaintext database connection passwords."
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Persist encrypted values. Without this flag, only report the count.",
    )
    args = parser.parse_args()
    migrate(apply=args.apply)


if __name__ == "__main__":
    main()
