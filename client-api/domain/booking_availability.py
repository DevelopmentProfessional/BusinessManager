"""Pure employee-slot availability policy for client bookings."""

from datetime import datetime, timedelta
from typing import Optional, Sequence


def appointment_slots_overlap(
    first_start: datetime,
    first_end: datetime,
    second_start: datetime,
    second_end: datetime,
) -> bool:
    """Return whether two appointment intervals overlap."""
    return first_start < second_end and first_end > second_start


def first_available_employee(
    employee_ids: Sequence[str],
    existing_schedules: Sequence[object],
    slot_start: datetime,
    slot_end: datetime,
) -> Optional[str]:
    """Return the first employee without an overlapping schedule."""
    for employee_id in employee_ids:
        has_conflict = any(
            str(schedule.employee_id) == employee_id
            and appointment_slots_overlap(
                slot_start,
                slot_end,
                schedule.appointment_date,
                schedule.appointment_date + timedelta(minutes=schedule.duration_minutes or 60),
            )
            for schedule in existing_schedules
        )
        if not has_conflict:
            return employee_id
    return None
