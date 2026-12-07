"""Provider/device choices for company-managed terminal setup."""


def _field(key: str, label: str, *, secret: bool = False) -> dict:
    return {"key": key, "label": label, "secret": secret}


_POWERTRANZ_FIELDS = [
    _field("merchant_reference", "Merchant account reference"),
    _field("terminal_reference", "Terminal or device ID"),
    _field("client_id", "Provider-issued client ID", secret=True),
    _field("client_secret", "Provider-issued client secret", secret=True),
]
_PESAPAL_FIELDS = [
    _field("merchant_reference", "Merchant account or till ID"),
    _field("terminal_reference", "Terminal or device ID"),
    _field("consumer_key", "Consumer key", secret=True),
    _field("consumer_secret", "Consumer secret", secret=True),
]


def _device(
    provider_id: str,
    device_id: str,
    label: str,
    category: str,
    fields: list[dict],
    search_text: str,
) -> dict:
    return {
        "provider_id": provider_id,
        "device_id": device_id,
        "label": label,
        "category": category,
        "search_text": search_text,
        "configuration_fields": fields,
        "payment_enabled": False,
        "status": "configuration_only",
    }


PAYMENT_TERMINAL_CATALOG = [
    _device(
        "powertranz",
        "amp_pos",
        "Powertranz - AMP POS",
        "Physical terminal",
        _POWERTRANZ_FIELDS,
        "Powertranz AMP Android AMV chip pin contactless NFC card present",
    ),
    _device(
        "powertranz",
        "softpos",
        "Powertranz - SoftPOS",
        "Tap on phone",
        _POWERTRANZ_FIELDS,
        "Powertranz SoftPOS phone tap contactless NFC",
    ),
    _device(
        "powertranz",
        "integrated_pos",
        "Powertranz - Integrated POS",
        "POS software integration",
        _POWERTRANZ_FIELDS,
        "Powertranz integrated point of sale POS software",
    ),
    _device(
        "pesapal",
        "smart_pos",
        "Pesapal - Smart POS",
        "Android terminal",
        _PESAPAL_FIELDS,
        "Pesapal Sabi Smart POS Android card M-Pesa",
    ),
    _device(
        "pesapal",
        "connected_pos",
        "Pesapal - Connected POS",
        "Connected terminal",
        _PESAPAL_FIELDS,
        "Pesapal Connected POS card M-Pesa",
    ),
    _device(
        "pesapal",
        "mobile_pos",
        "Pesapal - Mobile POS",
        "Mobile terminal",
        _PESAPAL_FIELDS,
        "Pesapal Mobile POS card M-Pesa",
    ),
    _device(
        "square",
        "square_terminal",
        "Square Terminal",
        "All-in-one terminal",
        [
            _field("application_id", "Application ID"),
            _field("location_id", "Location ID"),
            _field("device_code", "Device code"),
            _field("access_token", "Access token", secret=True),
        ],
        "Square Terminal countertop card reader",
    ),
    _device(
        "clover",
        "clover_flex",
        "Clover Flex",
        "Portable terminal",
        [
            _field("merchant_id", "Merchant ID"),
            _field("app_id", "Application ID"),
            _field("device_id", "Device ID"),
            _field("api_token", "API token", secret=True),
        ],
        "Clover Flex portable handheld POS",
    ),
    _device(
        "stripe",
        "stripe_reader",
        "Stripe Terminal Reader",
        "Terminal reader",
        [
            _field("location_id", "Location ID"),
            _field("reader_id", "Reader ID"),
            _field("secret_key", "Secret key", secret=True),
        ],
        "Stripe Terminal WisePOS E S700 reader",
    ),
]


def get_catalog_item(provider_id: str, device_id: str) -> dict | None:
    return next(
        (
            item
            for item in PAYMENT_TERMINAL_CATALOG
            if item["provider_id"] == provider_id and item["device_id"] == device_id
        ),
        None,
    )
