"""SQLModel persistence adapter for service-backed membership offerings."""

from uuid import UUID

from sqlmodel import Session, select

from models import Membership


class SqlModelServiceMembershipRepository:
    def __init__(self, session: Session):
        self._session = session

    def _find_for_service(self, service_id: UUID, company_id: str):
        return self._session.exec(
            select(Membership)
            .where(Membership.service_id == service_id)
            .where(Membership.company_id == company_id)
        ).first()

    def deactivate_for_service(self, service_id: UUID, company_id: str) -> None:
        existing = self._find_for_service(service_id, company_id)
        if existing:
            existing.is_active = False
            self._session.add(existing)

    def upsert_for_service(self, service, company_id: str, billing_frequency: str) -> None:
        existing = self._find_for_service(service.id, company_id)
        if existing is None:
            existing = Membership(
                name=service.name,
                description=service.description,
                price=service.price,
                billing_frequency=billing_frequency,
                service_id=service.id,
                company_id=company_id,
                is_active=True,
            )
        else:
            existing.name = service.name
            existing.description = service.description
            existing.price = service.price
            existing.billing_frequency = billing_frequency
            existing.is_active = True
        self._session.add(existing)
