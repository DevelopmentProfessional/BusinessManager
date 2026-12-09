"""Permission-page resolution rules for generic CRUD table endpoints."""


def resolve_generic_crud_permission_pages(table_name: str, action: str = "read") -> set[str]:
    """Return candidate permission pages for a generic CRUD table endpoint."""
    base = (table_name or "").strip().lower()
    pages = {base}
    if base.endswith("s"):
        pages.add(base[:-1])
    else:
        pages.add(f"{base}s")
    if base in {"user", "users"}:
        pages.add("employees")
    if base in {"leave_request", "leave_requests"}:
        pages.add("leave")
    if base in {
        "sale_transaction",
        "sale_transactions",
        "sale_transaction_item",
        "sale_transaction_items",
        "discount_rule",
        "discount_rules",
    }:
        pages.add("sales")
    if base in {"membership", "memberships", "client_membership", "client_memberships"}:
        pages.add("clients")
        pages.add("sales")
    if base in {"document_template", "document_templates"}:
        pages.add("templates")
        pages.add("documents")
    if base in {"insurance_plan", "insurance_plans"}:
        pages.add("insurance")
        pages.add("employees")
    if base in {"app_settings", "settings"}:
        pages.add("settings")
    if base in {"client_status", "client_statuses"}:
        pages.add("clients")
    if base in {"employee_status", "employee_statuses"}:
        pages.add("employees")
    if base in {
        "document_status",
        "document_statuses",
        "document_category",
        "document_categories",
        "document_tag",
        "document_tags",
    }:
        pages.add("documents")
    if base in {
        "supplier",
        "suppliers",
        "supplier_product",
        "supplier_products",
        "supplier_order",
        "supplier_orders",
    }:
        pages.add("suppliers")
        # Read-only cross-workflow resolution supports sales and scheduling screens.
        if action == "read":
            pages.add("inventory")
    if base in {
        "service_resource",
        "service_resources",
        "service_asset",
        "service_assets",
        "service_employee",
        "service_employees",
        "service_location",
        "service_locations",
        "service_recipe",
        "service_recipes",
    }:
        pages.add("services")
    if base in {
        "inventory_feature",
        "inventory_features",
        "descriptive_feature",
        "descriptive_features",
        "feature_option",
        "feature_options",
        "inventory_feature_option_data",
    }:
        pages.add("inventory")
        if action == "read":
            pages.add("sales")

    if action == "read":
        if base in {"service", "services"}:
            pages.add("sales")
            pages.add("schedule")
        if base in {"inventory", "item", "items"}:
            pages.add("sales")
        if base in {"client", "clients"}:
            pages.add("sales")
            pages.add("schedule")

    return {page for page in pages if page}
