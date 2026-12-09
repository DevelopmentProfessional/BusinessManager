from domain.crud_permissions import resolve_generic_crud_permission_pages


def test_read_permissions_include_required_cross_workflow_pages():
    assert resolve_generic_crud_permission_pages("services", "read") == {
        "services",
        "service",
        "sales",
        "schedule",
    }
    assert resolve_generic_crud_permission_pages("clients", "read") == {
        "clients",
        "client",
        "sales",
        "schedule",
    }


def test_cross_workflow_permissions_are_read_only():
    assert "inventory" in resolve_generic_crud_permission_pages("supplier", "read")
    assert "inventory" not in resolve_generic_crud_permission_pages("supplier", "write")
    assert "sales" in resolve_generic_crud_permission_pages("inventory_feature", "read")
    assert "sales" not in resolve_generic_crud_permission_pages("inventory_feature", "write")


def test_specialized_table_names_resolve_to_their_owning_pages():
    assert "employees" in resolve_generic_crud_permission_pages("users", "write")
    assert "documents" in resolve_generic_crud_permission_pages("document_template", "read")
    assert "sales" in resolve_generic_crud_permission_pages("client_membership", "delete")
