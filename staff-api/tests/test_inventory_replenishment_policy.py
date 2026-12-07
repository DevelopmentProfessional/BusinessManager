from datetime import datetime, timedelta

import pytest

from domain.inventory_replenishment import estimate_daily_usage


def test_usage_estimate_requires_history_and_three_active_days():
    now = datetime(2026, 6, 30)

    assert estimate_daily_usage(
        [(now - timedelta(days=10), 1.0)],
        now,
    ) is None
    assert estimate_daily_usage(
        [(now - timedelta(days=29), 1.0)] * 3,
        now,
    ) is None


def test_usage_estimate_ignores_missing_and_nonpositive_consumption():
    now = datetime(2026, 6, 30)
    rows = [
        (now - timedelta(days=day), 0.5)
        for day in range(1, 31)
    ]
    rows.extend([(None, 100), (now - timedelta(days=2), 0), (now, -10)])

    assert estimate_daily_usage(rows, now) == pytest.approx(0.5 * 0.7)


def test_usage_estimate_preserves_recent_and_prior_weighting():
    now = datetime(2026, 6, 30)
    recent = [(now - timedelta(days=day), 1.0) for day in range(1, 31)]
    prior = [(now - timedelta(days=day), 2.0) for day in range(31, 91)]

    assert estimate_daily_usage(recent + prior, now) == pytest.approx(1.3)


def test_usage_estimate_blends_comparable_prior_year_usage():
    now = datetime(2026, 6, 30)
    recent = [(now - timedelta(days=day), 1.0) for day in range(1, 31)]
    prior_year = [(now - timedelta(days=day), 4.0) for day in range(366, 396)]

    assert estimate_daily_usage(recent + prior_year, now) == pytest.approx(1.36)
