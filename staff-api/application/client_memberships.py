"""Application workflow for synchronizing a client's membership links."""

from typing import Optional, Protocol
from uuid import UUID


class ClientMembershipLink(Protocol):
    membership_id: UUID


class ClientMembershipRepository(Protocol):
    def existing_links(
        self,
        client_id: UUID,
        company_id: Optional[str],
    ) -> list[ClientMembershipLink]:
        """Load the client's current membership links."""

    def delete_link(self, link: ClientMembershipLink) -> None:
        """Delete one existing client-membership link."""

    def valid_membership_ids(
        self,
        membership_ids: set[UUID],
        company_id: Optional[str],
    ) -> set[UUID]:
        """Return membership IDs that are valid for the company."""

    def add_link(
        self,
        client_id: UUID,
        membership_id: UUID,
        company_id: Optional[str],
    ) -> None:
        """Add a client-membership link without committing."""


def sync_client_memberships(
    repository: ClientMembershipRepository,
    client_id: UUID,
    membership_ids: Optional[list[UUID]],
    company_id: Optional[str],
) -> None:
    """Reconcile supplied membership IDs against company-scoped links."""
    if membership_ids is None:
        return

    requested_ids = set(membership_ids)
    existing_links = repository.existing_links(client_id, company_id)
    existing_ids = {link.membership_id for link in existing_links}
    for link in existing_links:
        if link.membership_id not in requested_ids:
            repository.delete_link(link)

    to_add_ids = requested_ids - existing_ids
    if not to_add_ids:
        return
    valid_ids = repository.valid_membership_ids(to_add_ids, company_id)
    for membership_id in to_add_ids:
        if membership_id in valid_ids:
            repository.add_link(client_id, membership_id, company_id)
