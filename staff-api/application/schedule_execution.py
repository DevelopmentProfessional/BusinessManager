"""Application workflow for applying schedule inventory side effects."""

from typing import Protocol


class ScheduleExecutionRepository(Protocol):
    def reserve_assets(self, schedule: object, company_id: str) -> None:
        """Reserve assets for an active appointment."""

    def release_assets(self, schedule_id: object) -> None:
        """Release reservations for an inactive appointment."""

    def consume_service_resources(self, schedule: object, company_id: str) -> list[dict]:
        """Consume resources for a completed appointment."""


def apply_schedule_execution(
    repository: ScheduleExecutionRepository,
    schedule: object,
    company_id: str,
) -> list[dict]:
    """Reserve, release, or consume resources according to schedule status."""
    status = str(getattr(schedule, "status", None) or "").lower()
    if status in {"scheduled", "confirmed"}:
        repository.reserve_assets(schedule, company_id)
        return []

    repository.release_assets(schedule.id)
    if status == "completed":
        return repository.consume_service_resources(schedule, company_id)
    return []
