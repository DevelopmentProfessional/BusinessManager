"""Pure billing-frequency policy for service-backed memberships."""


def subscription_billing_frequency(interval_unit: str, interval_count: int) -> str:
    return {
        ("day", 1): "daily",
        ("week", 1): "weekly",
        ("month", 1): "monthly",
        ("year", 1): "yearly",
    }.get((interval_unit, interval_count), "custom")
