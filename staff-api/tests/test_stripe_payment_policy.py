from types import SimpleNamespace

import pytest

from domain.stripe_payments import (
    resolve_stripe_checkout_base_url,
    resolve_stripe_payment_settings,
    stripe_webhook_secret_candidates,
)


def test_missing_stripe_settings_are_disabled_and_use_test_mode():
    settings = resolve_stripe_payment_settings(None)

    assert settings.as_legacy_dict() == {
        "enabled": False,
        "mode": "test",
        "secret_key": None,
        "webhook_secret": None,
        "webhook_secrets": [],
    }


def test_environment_specific_stripe_credentials_take_precedence():
    row = SimpleNamespace(
        stripe_enabled=True,
        stripe_mode=" LIVE ",
        stripe_secret_key="legacy-secret",
        stripe_webhook_secret="legacy-hook",
        stripe_test_secret_key="test-secret",
        stripe_live_secret_key=" live-secret ",
        stripe_test_webhook_secret="test-hook",
        stripe_live_webhook_secret=" live-hook ",
    )

    settings = resolve_stripe_payment_settings(row)

    assert settings.enabled is True
    assert settings.mode == "live"
    assert settings.secret_key == "live-secret"
    assert settings.webhook_secret == "live-hook"
    assert settings.webhook_secrets == ("live-hook", "test-hook", "legacy-hook")
    assert "live-secret" not in repr(settings)


def test_legacy_credentials_are_used_only_when_environment_credentials_are_absent():
    legacy = SimpleNamespace(
        stripe_secret_key="legacy-secret",
        stripe_webhook_secret="legacy-hook",
    )
    settings = resolve_stripe_payment_settings(legacy)
    assert settings.secret_key == "legacy-secret"
    assert settings.webhook_secret == "legacy-hook"

    partially_configured = SimpleNamespace(
        stripe_secret_key="legacy-secret",
        stripe_test_secret_key="",
        stripe_live_secret_key="live-secret",
        stripe_webhook_secret="legacy-hook",
        stripe_test_webhook_secret="",
        stripe_live_webhook_secret="",
    )
    settings = resolve_stripe_payment_settings(partially_configured)
    assert settings.mode == "test"
    assert settings.secret_key is None
    assert settings.webhook_secret is None


def test_webhook_secret_candidates_follow_mode_order_and_deduplicate():
    rows = [
        SimpleNamespace(
            stripe_mode="live",
            stripe_live_webhook_secret=" live ",
            stripe_test_webhook_secret="test",
            stripe_webhook_secret="legacy",
        ),
        SimpleNamespace(
            stripe_mode="test",
            stripe_live_webhook_secret="live",
            stripe_test_webhook_secret=" test ",
            stripe_webhook_secret="legacy",
        ),
    ]

    assert stripe_webhook_secret_candidates(rows, " env ") == [
        "live",
        "legacy",
        "test",
        "env",
    ]


@pytest.mark.parametrize(
    ("origin", "configured_url", "expected"),
    [
        (" https://app.vadpivi.com/ ", "https://default.example/", "https://app.vadpivi.com"),
        ("http://localhost:5174", "https://default.example/", "http://localhost:5174"),
        ("https://attacker.example", "https://default.example/", "https://default.example"),
        (None, "https://default.example/", "https://default.example"),
    ],
)
def test_checkout_url_uses_only_configured_or_allowed_origins(origin, configured_url, expected):
    assert resolve_stripe_checkout_base_url(origin, configured_url) == expected
