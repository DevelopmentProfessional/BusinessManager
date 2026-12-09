"""Pure Stripe credential and checkout URL policies."""

from dataclasses import dataclass, field
from typing import Any, Optional, Sequence


@dataclass(frozen=True)
class StripePaymentSettings:
    enabled: bool
    mode: str
    secret_key: Optional[str] = field(repr=False)
    webhook_secret: Optional[str] = field(repr=False)
    webhook_secrets: tuple[str, ...] = field(repr=False)

    def as_legacy_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "mode": self.mode,
            "secret_key": self.secret_key,
            "webhook_secret": self.webhook_secret,
            "webhook_secrets": list(self.webhook_secrets),
        }


def resolve_stripe_payment_settings(settings: object | None) -> StripePaymentSettings:
    if settings is None:
        return StripePaymentSettings(False, "test", None, None, ())

    mode = str(getattr(settings, "stripe_mode", "test") or "test").strip().lower()
    mode = "live" if mode == "live" else "test"

    def clean(value: Any) -> str:
        return str(value).strip() if value is not None else ""

    legacy_secret = clean(getattr(settings, "stripe_secret_key", None))
    legacy_webhook = clean(getattr(settings, "stripe_webhook_secret", None))
    test_secret = clean(getattr(settings, "stripe_test_secret_key", None))
    live_secret = clean(getattr(settings, "stripe_live_secret_key", None))
    test_webhook = clean(getattr(settings, "stripe_test_webhook_secret", None))
    live_webhook = clean(getattr(settings, "stripe_live_webhook_secret", None))
    has_environment_credentials = any((test_secret, live_secret, test_webhook, live_webhook))

    active_secret = live_secret if mode == "live" else test_secret
    if not active_secret and not has_environment_credentials:
        active_secret = legacy_secret

    active_webhook = live_webhook if mode == "live" else test_webhook
    if not active_webhook and not has_environment_credentials:
        active_webhook = legacy_webhook

    webhook_secrets = tuple(
        dict.fromkeys(
            secret
            for secret in (active_webhook, test_webhook, live_webhook, legacy_webhook)
            if secret
        )
    )
    return StripePaymentSettings(
        enabled=bool(getattr(settings, "stripe_enabled", False)),
        mode=mode,
        secret_key=active_secret or None,
        webhook_secret=active_webhook or None,
        webhook_secrets=webhook_secrets,
    )


def stripe_webhook_secret_candidates(
    settings_rows: Sequence[object],
    environment_secret: Optional[str],
) -> list[str]:
    secrets = []
    for row in settings_rows:
        mode = str(getattr(row, "stripe_mode", "test") or "test").strip().lower()
        mode = "live" if mode == "live" else "test"
        candidates = [
            (getattr(row, "stripe_live_webhook_secret", None) or "").strip(),
            (getattr(row, "stripe_test_webhook_secret", None) or "").strip(),
            (getattr(row, "stripe_webhook_secret", None) or "").strip(),
        ]
        if mode == "live":
            candidates = [candidates[0], candidates[2], candidates[1]]
        else:
            candidates = [candidates[1], candidates[2], candidates[0]]

        for secret in candidates:
            if secret and secret not in secrets:
                secrets.append(secret)

    cleaned_environment_secret = (environment_secret or "").strip()
    if cleaned_environment_secret and cleaned_environment_secret not in secrets:
        secrets.append(cleaned_environment_secret)
    return secrets


def resolve_stripe_checkout_base_url(origin: Optional[str], configured_url: str) -> str:
    configured = configured_url.rstrip("/")
    allowed = {
        configured,
        "https://app.vadpivi.com",
        "https://vadpivi.com",
        "http://localhost:5173",
        "http://localhost:5174",
    }
    normalized_origin = (origin or "").strip().rstrip("/")
    return normalized_origin if normalized_origin in allowed else configured
