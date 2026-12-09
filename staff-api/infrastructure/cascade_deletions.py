"""SQLModel cleanup adapter for generic entity deletion cascades."""

from sqlalchemy import and_
from sqlmodel import Session, select
from uuid import UUID

from models import (
    AssetUnit,
    Attendance,
    BundleComponent,
    ChatMessage,
    Client,
    ClientCartItem,
    ClientMembership,
    Document,
    FeatureOption,
    Inventory,
    InventoryCost,
    InventoryFeature,
    InventoryFeatureCombination,
    InventoryFeatureOptionData,
    InventoryImage,
    LeaveRequest,
    MixComponent,
    MixConfig,
    OffboardingRequest,
    OnboardingRequest,
    PaySlip,
    ProductAsset,
    ProductLocation,
    ProductResource,
    ProcurementOrderLine,
    SaleTransaction,
    SaleTransactionItem,
    Schedule,
    ScheduleAttendee,
    ScheduleDocument,
    ServiceAsset,
    ServiceEmployee,
    ServiceLocation,
    ServiceRecipe,
    ServiceResource,
    User,
    UserPermission,
)


class SqlModelCascadeDeletionRepository:
    def __init__(self, session: Session):
        self._session = session

    def delete_dependencies(self, table_name: str, record_id: UUID) -> None:
        normalized_table = table_name.lower()

        def delete_rows(model, **filters) -> None:
            if any(not hasattr(model, column) for column in filters):
                return
            rows = self._session.exec(
                select(model).where(
                    and_(*[getattr(model, column) == value for column, value in filters.items()])
                )
            ).all()
            for row in rows:
                self._session.delete(row)

        def nullify_references(model, filter_column: str, filter_value, null_column: str) -> None:
            if not hasattr(model, filter_column) or not hasattr(model, null_column):
                return
            rows = self._session.exec(
                select(model).where(getattr(model, filter_column) == filter_value)
            ).all()
            for row in rows:
                setattr(row, null_column, None)
                self._session.add(row)

        if normalized_table == "inventory":
            inventory_id = record_id
            delete_rows(InventoryCost, inventory_id=inventory_id)
            delete_rows(InventoryImage, inventory_id=inventory_id)
            delete_rows(AssetUnit, inventory_id=inventory_id)
            delete_rows(InventoryFeature, inventory_id=inventory_id)
            delete_rows(InventoryFeatureOptionData, inventory_id=inventory_id)
            delete_rows(InventoryFeatureCombination, inventory_id=inventory_id)
            delete_rows(ProcurementOrderLine, inventory_id=inventory_id)
            delete_rows(ProductResource, inventory_id=inventory_id)
            delete_rows(ProductResource, resource_id=inventory_id)
            delete_rows(ProductAsset, inventory_id=inventory_id)
            delete_rows(ProductAsset, asset_id=inventory_id)
            delete_rows(ProductLocation, inventory_id=inventory_id)
            delete_rows(ProductLocation, location_id=inventory_id)
            delete_rows(MixConfig, inventory_id=inventory_id)
            delete_rows(MixComponent, mix_id=inventory_id)
            delete_rows(MixComponent, component_id=inventory_id)
            delete_rows(BundleComponent, bundle_id=inventory_id)
            delete_rows(BundleComponent, component_id=inventory_id)
            delete_rows(ClientCartItem, item_id=inventory_id)
            delete_rows(ServiceResource, inventory_id=inventory_id)
            delete_rows(ServiceAsset, inventory_id=inventory_id)
            delete_rows(ServiceLocation, inventory_id=inventory_id)

        elif normalized_table == "service":
            service_id = record_id
            delete_rows(ServiceResource, service_id=service_id)
            delete_rows(ServiceAsset, service_id=service_id)
            delete_rows(ServiceEmployee, service_id=service_id)
            delete_rows(ServiceLocation, service_id=service_id)
            delete_rows(ServiceRecipe, service_id=service_id)
            nullify_references(Schedule, "service_id", service_id, "service_id")
            nullify_references(Inventory, "service_id", service_id, "service_id")

        elif normalized_table in ("client", "clients"):
            client_id = record_id
            delete_rows(ClientMembership, client_id=client_id)
            nullify_references(Schedule, "client_id", client_id, "client_id")
            delete_rows(ScheduleAttendee, client_id=client_id)
            delete_rows(ClientCartItem, client_id=client_id)
            nullify_references(SaleTransaction, "client_id", client_id, "client_id")

        elif normalized_table in ("membership", "memberships"):
            delete_rows(ClientMembership, membership_id=record_id)

        elif normalized_table in ("schedule", "schedules"):
            schedule_id = record_id
            delete_rows(ScheduleAttendee, schedule_id=schedule_id)
            delete_rows(ScheduleDocument, schedule_id=schedule_id)
            nullify_references(Schedule, "parent_schedule_id", schedule_id, "parent_schedule_id")
            nullify_references(SaleTransaction, "schedule_id", schedule_id, "schedule_id")

        elif normalized_table in ("user", "users"):
            user_id = record_id
            delete_rows(UserPermission, user_id=user_id)
            delete_rows(ScheduleAttendee, user_id=user_id)
            delete_rows(Attendance, user_id=user_id)
            delete_rows(LeaveRequest, user_id=user_id)
            delete_rows(OnboardingRequest, user_id=user_id)
            delete_rows(OffboardingRequest, user_id=user_id)
            delete_rows(PaySlip, employee_id=user_id)
            delete_rows(ChatMessage, sender_id=user_id)
            delete_rows(ChatMessage, receiver_id=user_id)
            nullify_references(User, "reports_to", user_id, "reports_to")

        elif normalized_table == "sale_transaction":
            delete_rows(SaleTransactionItem, sale_transaction_id=record_id)

        elif normalized_table == "descriptive_feature":
            delete_rows(InventoryFeatureOptionData, feature_id=record_id)
            delete_rows(InventoryFeature, feature_id=record_id)
            delete_rows(FeatureOption, feature_id=record_id)

        elif normalized_table == "feature_option":
            delete_rows(InventoryFeatureOptionData, option_id=record_id)

        elif normalized_table == "document_category":
            nullify_references(Document, "category_id", record_id, "category_id")

        elif normalized_table == "document_status":
            nullify_references(Document, "status_id", record_id, "status_id")

        elif normalized_table == "client_status":
            nullify_references(Client, "status_id", record_id, "status_id")

        elif normalized_table == "employee_status":
            nullify_references(User, "status_id", record_id, "status_id")
