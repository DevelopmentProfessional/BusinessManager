"""Application workflow for synchronizing service-backed memberships."""

from typing import Protocol
from uuid import UUID

from domain.service_memberships import subscription_billing_frequency


class ServiceMembershipRepository(Protocol):
    def deactivate_for_service(self, service_id: UUID, company_id: str) -> None:
        """Deactivate an existing membership for a non-subscription service."""

    def upsert_for_service(self, service: object, company_id: str, billing_frequency: str) -> None:
        """Create or update the membership offering for a subscription service."""


def sync_service_subscription_membership(
    repository: ServiceMembershipRepository,
    service: object,
    company_id: str,
) -> None:
    service_id = service.id
    if str(getattr(service, "sale_type", "one_time") or "one_time") != "subscription":
        repository.deactivate_for_service(service_id, company_id)
        return

    interval_count = int(getattr(service, "subscription_interval_count", None) or 1)
    interval_unit = str(getattr(service, "subscription_interval_unit", None) or "month")
    billing_frequency = subscription_billing_frequency(interval_unit, interval_count)
    repository.upsert_for_service(service, company_id, billing_frequency)
