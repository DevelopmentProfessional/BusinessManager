"""Adapter for schedule inventory side effects."""

from service_appointments import (
    consume_schedule_service_resources,
    release_schedule_assets,
    reserve_schedule_assets,
)


class SqlModelScheduleExecutionRepository:
    def __init__(self, session):
        self._session = session

    def reserve_assets(self, schedule, company_id: str) -> None:
        reserve_schedule_assets(self._session, schedule, company_id)

    def release_assets(self, schedule_id) -> None:
        release_schedule_assets(self._session, schedule_id)

    def consume_service_resources(self, schedule, company_id: str) -> list[dict]:
        return consume_schedule_service_resources(self._session, schedule, company_id)
