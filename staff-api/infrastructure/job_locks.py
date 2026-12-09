"""PostgreSQL advisory lock for cross-process scheduled-job coordination."""

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import text
from sqlalchemy.engine import Connection


WORKER_LOCK_NAMESPACE = 1_122_360_786
INVENTORY_REPLENISHMENT_LOCK_ID = 1


@contextmanager
def postgres_advisory_lock(
    connection: Connection,
    namespace_id: int,
    lock_id: int,
) -> Iterator[bool]:
    """Try a session-level lock and release it on the same connection."""
    try:
        acquired = bool(
            connection.execute(
                text("SELECT pg_try_advisory_lock(:namespace_id, :lock_id)"),
                {"namespace_id": namespace_id, "lock_id": lock_id},
            ).scalar_one()
        )
        connection.commit()
    except Exception:
        connection.invalidate()
        raise

    if not acquired:
        yield False
        return

    try:
        yield True
    finally:
        try:
            released = bool(
                connection.execute(
                    text("SELECT pg_advisory_unlock(:namespace_id, :lock_id)"),
                    {"namespace_id": namespace_id, "lock_id": lock_id},
                ).scalar_one()
            )
            connection.commit()
            if not released:
                raise RuntimeError("PostgreSQL advisory job lock was not held during release.")
        except Exception:
            connection.invalidate()
            raise
