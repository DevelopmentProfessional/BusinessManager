"""Pure cancellation charge and refund calculations for client bookings."""

from typing import Optional


def calculate_soft_booking_cancellation_charge(
    cancellation_percentage: float,
    service_price: Optional[float],
) -> float:
    return round(
        (cancellation_percentage / 100.0) * (service_price if service_price else 0.0),
        2,
    )


def calculate_locked_booking_refund(
    refund_percentage: float,
    amount_paid: float,
) -> float:
    return round((refund_percentage / 100.0) * amount_paid, 2)
