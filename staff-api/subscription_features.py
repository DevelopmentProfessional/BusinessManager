"""Company subscription feature groups and their staff-page entitlements."""

SUBSCRIPTION_FEATURE_GROUPS = {
    "basic": {"employees"},
    "reporting": {"reports"},
    "inventory_management": {"inventory"},
    "client_management": {"clients", "client_portal"},
    "document_management": {"documents", "templates"},
    "pos_transactions": {"sales", "inventory", "services"},
    "scheduling": {"schedule"},
}

SUBSCRIPTION_FEATURE_LABELS = {
    "basic": "Basic (Profile, Employees)",
    "reporting": "Reporting and Analytics (Reports)",
    "inventory_management": "Inventory Management (Inventory)",
    "client_management": "Client Management (Clients / Client Portal)",
    "document_management": "Document Management (Documents)",
    "pos_transactions": "POS Transactions (Sales / Products / Services)",
    "scheduling": "Scheduling (Schedule)",
}

SUBSCRIPTION_FEATURE_CODES = set(SUBSCRIPTION_FEATURE_GROUPS)

STAFF_PERMISSION_PAGES = (
    "clients",
    "inventory",
    "suppliers",
    "sales",
    "services",
    "employees",
    "schedule",
    "attendance",
    "documents",
    "templates",
    "insurance",
    "tasks",
    "leave",
    "reports",
    "payments",
    "admin",
)


def expand_subscription_features(features):
    """Return concrete staff/client capabilities from configured group codes."""
    expanded = set()
    for feature in features or []:
        expanded.update(SUBSCRIPTION_FEATURE_GROUPS.get(feature, {feature}))
    return expanded
