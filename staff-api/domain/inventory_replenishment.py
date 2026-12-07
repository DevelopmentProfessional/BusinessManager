"""Pure inventory replenishment policies."""

from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Iterable, Optional


MIN_USAGE_HISTORY_DAYS = 28


def estimate_daily_usage(
    consumptions: Iterable[tuple[Optional[datetime], float]],
    now: datetime,
) -> Optional[float]:
    """Estimate daily demand from consumption timestamps and quantities."""
    rows = [
        (created_at, float(quantity or 0))
        for created_at, quantity in consumptions
        if created_at and float(quantity or 0) > 0
    ]
    if not rows:
        return None

    first_use = min(created_at for created_at, _ in rows)
    if (now - first_use).days < MIN_USAGE_HISTORY_DAYS:
        return None
    active_days = {created_at.date() for created_at, _ in rows}
    if len(active_days) < 3:
        return None

    daily_totals: dict[date, float] = defaultdict(float)
    for created_at, quantity in rows:
        daily_totals[created_at.date()] += quantity

    recent_start = (now - timedelta(days=30)).date()
    prior_start = (now - timedelta(days=90)).date()
    recent = sum(value for day, value in daily_totals.items() if day >= recent_start) / 30
    prior = sum(
        value for day, value in daily_totals.items() if prior_start <= day < recent_start
    ) / 60
    trend_rate = 0.7 * recent + 0.3 * prior

    year_start = (now - timedelta(days=395)).date()
    year_end = (now - timedelta(days=365)).date()
    comparable_year_usage = sum(
        value for day, value in daily_totals.items() if year_start <= day < year_end
    ) / 30
    has_year_comparison = any(year_start <= day < year_end for day in daily_totals)
    rate = (
        0.8 * trend_rate + 0.2 * comparable_year_usage
        if has_year_comparison
        else trend_rate
    )
    return max(0.0, rate)
