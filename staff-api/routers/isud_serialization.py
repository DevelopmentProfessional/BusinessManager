"""Response and undo serialization helpers for generic ISUD routes."""

import json
from datetime import datetime
from typing import Any, Dict, Optional
from uuid import UUID

from sqlmodel import select as sql_select

from models import *
from routers.inventory_images import _image_to_read

READ_SCHEMA_MAP = {
    'client': ClientRead,
    'clients': ClientRead,
    'membership': MembershipRead,
    'memberships': MembershipRead,
    'client_membership': ClientMembershipRead,
    'client_memberships': ClientMembershipRead,
    'inventory': InventoryRead,
    'service': ServiceRead,
    'services': ServiceRead,
    'user': UserRead,
    'users': UserRead,
    'schedule': ScheduleRead,
    'schedules': ScheduleRead,
    'schedule_attendee': ScheduleAttendeeRead,
    'schedule_attendees': ScheduleAttendeeRead,
    'document': DocumentRead,
    'documents': DocumentRead,
    'role': RoleRead,
    'roles': RoleRead,
    'role_permission': RolePermissionRead,
    'role_permissions': RolePermissionRead,
    'user_permission': UserPermissionRead,
    'user_permissions': UserPermissionRead,
    'app_settings': AppSettingsRead,
    'inventory_image': InventoryImageRead,
    'inventory_images': InventoryImageRead,
    'database_connection': DatabaseConnectionRead,
    'database_connections': DatabaseConnectionRead,
    'department': DepartmentRead,
    'departments': DepartmentRead,
    'supplier': SupplierRead,
    'suppliers': SupplierRead,
    'attendance': AttendanceRead,
    'insurance_plan': InsurancePlanRead,
    'insurance_plans': InsurancePlanRead,
    'leave_request': LeaveRequestRead,
    'leave_requests': LeaveRequestRead,
    'onboarding_request': OnboardingRequestRead,
    'onboarding_requests': OnboardingRequestRead,
    'offboarding_request': OffboardingRequestRead,
    'offboarding_requests': OffboardingRequestRead,
    'sale_transaction': SaleTransactionRead,
    'sale_transactions': SaleTransactionRead,
    'sale_transaction_item': SaleTransactionItemRead,
    'sale_transaction_items': SaleTransactionItemRead,
    'service_resource': ServiceResourceRead,
    'service_resources': ServiceResourceRead,
    'service_asset': ServiceAssetRead,
    'service_assets': ServiceAssetRead,
    'service_employee': ServiceEmployeeRead,
    'service_employees': ServiceEmployeeRead,
    'service_location': ServiceLocationRead,
    'service_locations': ServiceLocationRead,
    'service_recipe': ServiceRecipeRead,
    'service_recipes': ServiceRecipeRead,
    'product_resource': ProductResourceRead,
    'product_resources': ProductResourceRead,
    'product_asset': ProductAssetRead,
    'product_assets': ProductAssetRead,
    'product_location': ProductLocationRead,
    'product_locations': ProductLocationRead,
    'bundle_component': BundleComponentRead,
    'bundle_components': BundleComponentRead,
    'mix_config': MixConfigRead,
    'mix_component': MixComponentRead,
    'mix_components': MixComponentRead,
    'discount_rule': DiscountRuleRead,
    'discount_rules': DiscountRuleRead,
    'client_order': ClientOrderRead,
    'client_orders': ClientOrderRead,
    'client_order_item': ClientOrderItemRead,
    'client_order_items': ClientOrderItemRead,
}


def _client_membership_payload(record, client_memberships, membership_lookup):
    """Build membership_ids/names for one client from preloaded link rows."""
    selected_ids = []
    selected_names = []
    for link in client_memberships:
        selected_ids.append(link.membership_id)
        membership = membership_lookup.get(link.membership_id)
        if membership:
            selected_names.append(membership.name)
    return selected_ids, selected_names


def _serialize_clients_batch(records, session):
    """
    Serialize many clients with batched membership lookups.
    Avoids N+1 queries (per-client membership reload was timing out list GET /isud/clients).
    """
    if not records:
        return []

    read_schema = READ_SCHEMA_MAP.get("clients")
    if not read_schema:
        return [_serialize_record(record, "clients", session) for record in records]

    client_ids = [record.id for record in records]
    company_id = getattr(records[0], "company_id", None)

    cm_stmt = sql_select(ClientMembership).where(ClientMembership.client_id.in_(client_ids))
    memberships_stmt = sql_select(Membership)
    if company_id:
        cm_stmt = cm_stmt.where(ClientMembership.company_id == company_id)
        memberships_stmt = memberships_stmt.where(Membership.company_id == company_id)

    all_links = session.exec(cm_stmt).all()
    membership_rows = session.exec(memberships_stmt).all()
    membership_lookup = {m.id: m for m in membership_rows}

    links_by_client: Dict[UUID, list] = {}
    for link in all_links:
        links_by_client.setdefault(link.client_id, []).append(link)

    results = []
    for record in records:
        try:
            record_dict = record.model_dump() if hasattr(record, "model_dump") else record.__dict__.copy()
            selected_ids, selected_names = _client_membership_payload(
                record, links_by_client.get(record.id, []), membership_lookup
            )
            record_dict["membership_ids"] = selected_ids
            record_dict["membership_names"] = selected_names
            validated = read_schema.model_validate(record_dict)
            if hasattr(validated, "model_dump"):
                results.append(validated.model_dump(mode="json"))
            else:
                results.append(validated)
        except Exception as e:
            print(f"Warning: Failed to serialize client {getattr(record, 'id', 'unknown')}: {e}")
            results.append(_serialize_record(record, "clients", session))
    return results


def _serialize_record(record, table_name: str, session=None):
    """Serialize a record using the appropriate Read schema if available."""
    if record is None:
        return None
        
    read_schema = READ_SCHEMA_MAP.get(table_name.lower())
    if read_schema:
        if table_name.lower() in ['client', 'clients'] and session:
            try:
                record_dict = record.model_dump() if hasattr(record, 'model_dump') else record.__dict__.copy()
                cm_stmt = sql_select(ClientMembership).where(ClientMembership.client_id == record.id)
                if getattr(record, 'company_id', None):
                    cm_stmt = cm_stmt.where(ClientMembership.company_id == record.company_id)
                client_memberships = session.exec(cm_stmt).all()

                memberships_stmt = sql_select(Membership)
                if getattr(record, 'company_id', None):
                    memberships_stmt = memberships_stmt.where(Membership.company_id == record.company_id)
                membership_lookup = {m.id: m for m in session.exec(memberships_stmt).all()}

                selected_ids, selected_names = _client_membership_payload(
                    record, client_memberships, membership_lookup
                )
                record_dict['membership_ids'] = selected_ids
                record_dict['membership_names'] = selected_names

                validated = read_schema.model_validate(record_dict)
                if hasattr(validated, 'model_dump'):
                    return validated.model_dump(mode='json')
                return validated
            except Exception as e:
                print(f"Warning: Failed to include client memberships for client {getattr(record, 'id', 'unknown')}: {e}")

        # Special handling for inventory to include images
        if table_name.lower() in ['inventory'] and session:
            try:
                # Load images for this inventory item
                images_stmt = sql_select(InventoryImage).where(
                    InventoryImage.inventory_id == record.id
                ).order_by(InventoryImage.sort_order)
                images = session.exec(images_stmt).all()

                # Convert record to dict and add images
                record_dict = record.model_dump() if hasattr(record, 'model_dump') else record.__dict__.copy()
                record_dict['images'] = [
                    _image_to_read(img).model_dump(mode='json')
                    for img in images
                ]

                # Resolve supplier name from the FK
                if record.supplier_id:
                    supplier = session.get(Supplier, record.supplier_id)
                    record_dict['supplier_name'] = supplier.name if supplier else None
                else:
                    record_dict['supplier_name'] = None

                # Create and return the read schema instance
                validated = read_schema.model_validate(record_dict)
                if hasattr(validated, 'model_dump'):
                    return validated.model_dump(mode='json')
                return validated
            except Exception as e:
                # Fallback to basic serialization if image loading fails
                print(f"Warning: Failed to load images for inventory {record.id}: {e}")
        
        # Use from_orm_safe if available (for custom conversion logic)
        if hasattr(read_schema, 'from_orm_safe'):
            result = read_schema.from_orm_safe(record)
            # Convert to dict if it's a SQLModel instance
            if hasattr(result, 'model_dump'):
                return result.model_dump(mode='json')
            return result
        # Otherwise use model_validate with from_attributes
        try:
            validated = read_schema.model_validate(record)
            # CRITICAL: Convert to dict so all fields are included and relationships excluded
            if hasattr(validated, 'model_dump'):
                return validated.model_dump(mode='json')
            return validated
        except Exception as e:
            # Fallback: use model_dump directly with relationship exclusion
            if hasattr(record, 'model_dump'):
                return record.model_dump(mode='json', exclude={'supplier', 'inventory_items', 'schedules'})
            raise
    
    # No schema - use model_dump directly with relationship exclusion
    if hasattr(record, 'model_dump'):
        return record.model_dump(mode='json', exclude={'supplier', 'inventory_items', 'schedules'})
    return record


def _serialize_records(records, table_name: str, session=None):
    """Serialize multiple records using the appropriate Read schema."""
    if not records:
        return []

    if table_name.lower() in ("client", "clients") and session:
        return _serialize_clients_batch(records, session)

    # Special handling for inventory to include images
    if table_name.lower() in ['inventory'] and session:
        return [_serialize_record(record, table_name, session) for record in records]
        
    read_schema = READ_SCHEMA_MAP.get(table_name.lower())
    if read_schema:
        if hasattr(read_schema, 'from_orm_safe'):
            results = [read_schema.from_orm_safe(r) for r in records]
            return [(r.model_dump(mode='json') if hasattr(r, 'model_dump') else r) for r in results]
        try:
            validated_list = [read_schema.model_validate(r) for r in records]
            return [(v.model_dump(mode='json') if hasattr(v, 'model_dump') else v) for v in validated_list]
        except Exception:
            return [(r.model_dump(mode='json', exclude={'supplier', 'inventory_items', 'schedules'}) if hasattr(r, 'model_dump') else r) for r in records]
    
    # No schema - use model_dump directly with relationship exclusion
    return [(r.model_dump(mode='json', exclude={'supplier', 'inventory_items', 'schedules'}) if hasattr(r, 'model_dump') else r) for r in records]


def _serialize_row_to_json(record: Any) -> str:
    """Serialize all column attributes of a SQLModel instance to a JSON string."""
    data = {}
    for col in record.__table__.columns:
        val = getattr(record, col.name, None)
        if isinstance(val, UUID):
            data[col.name] = str(val)
        elif isinstance(val, datetime):
            data[col.name] = val.isoformat()
        elif hasattr(val, "value"):
            data[col.name] = val.value
        elif isinstance(val, (bytes, bytearray)):
            data[col.name] = None
        else:
            data[col.name] = val
    return json.dumps(data)
