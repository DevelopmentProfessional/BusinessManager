"""SQLModel persistence adapter for client-membership links."""

from typing import Optional
from uuid import UUID

from sqlmodel import Session, select

from application.client_memberships import ClientMembershipLink
from models import ClientMembership, Membership


class SqlModelClientMembershipRepository:
    def __init__(self, session: Session):
        self._session = session

    def existing_links(
        self,
        client_id: UUID,
        company_id: Optional[str],
    ) -> list[ClientMembership]:
        statement = select(ClientMembership).where(ClientMembership.client_id == client_id)
        if company_id:
            statement = statement.where(ClientMembership.company_id == company_id)
        return self._session.exec(statement).all()

    def delete_link(self, link: ClientMembershipLink) -> None:
        self._session.delete(link)

    def valid_membership_ids(
        self,
        membership_ids: set[UUID],
        company_id: Optional[str],
    ) -> set[UUID]:
        statement = select(Membership).where(Membership.id.in_(membership_ids))
        if company_id:
            statement = statement.where(Membership.company_id == company_id)
        return {membership.id for membership in self._session.exec(statement).all()}

    def add_link(
        self,
        client_id: UUID,
        membership_id: UUID,
        company_id: Optional[str],
    ) -> None:
        self._session.add(
            ClientMembership(
                client_id=client_id,
                membership_id=membership_id,
                company_id=company_id,
            )
        )
