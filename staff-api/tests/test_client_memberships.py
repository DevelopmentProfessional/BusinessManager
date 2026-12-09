from types import SimpleNamespace
from uuid import uuid4

from application.client_memberships import sync_client_memberships
from infrastructure.client_memberships import SqlModelClientMembershipRepository
from models import ClientMembership, Membership


class FakeResult:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return self.rows


class FakeRepository:
    def __init__(self, links=(), valid_ids=()):
        self.links = list(links)
        self.valid_ids = set(valid_ids)
        self.deleted = []
        self.added = []
        self.validated = []

    def existing_links(self, _client_id, _company_id):
        return self.links

    def delete_link(self, link):
        self.deleted.append(link)

    def valid_membership_ids(self, membership_ids, _company_id):
        self.validated.append(membership_ids)
        return self.valid_ids

    def add_link(self, client_id, membership_id, company_id):
        self.added.append((client_id, membership_id, company_id))


class FakeSession:
    def __init__(self, query_results):
        self.query_results = list(query_results)
        self.deleted = []
        self.added = []

    def exec(self, _statement):
        return FakeResult(self.query_results.pop(0))

    def delete(self, record):
        self.deleted.append(record)

    def add(self, record):
        self.added.append(record)


def test_sync_client_memberships_reconciles_and_ignores_invalid_ids():
    client_id = uuid4()
    company_id = "company-a"
    keep_id, remove_id, add_id, invalid_id = (uuid4() for _ in range(4))
    keep_link = SimpleNamespace(membership_id=keep_id)
    remove_link = SimpleNamespace(membership_id=remove_id)
    repository = FakeRepository([keep_link, remove_link], [add_id])

    sync_client_memberships(
        repository,
        client_id,
        [keep_id, add_id, invalid_id],
        company_id,
    )

    assert repository.deleted == [remove_link]
    assert repository.validated == [{add_id, invalid_id}]
    assert repository.added == [(client_id, add_id, company_id)]


def test_sync_client_memberships_leaves_links_unchanged_when_ids_are_omitted():
    repository = FakeRepository()

    sync_client_memberships(repository, uuid4(), None, "company-a")

    assert repository.deleted == []
    assert repository.validated == []
    assert repository.added == []


def test_sqlmodel_repository_applies_company_filter_and_adds_only_valid_memberships():
    client_id = uuid4()
    company_id = "company-a"
    keep_id, remove_id, add_id = (uuid4() for _ in range(3))
    keep_link = ClientMembership(
        client_id=client_id,
        membership_id=keep_id,
        company_id=company_id,
    )
    remove_link = ClientMembership(
        client_id=client_id,
        membership_id=remove_id,
        company_id=company_id,
    )
    valid_membership = Membership(id=add_id, name="Valid", company_id=company_id)
    session = FakeSession([[keep_link, remove_link], [valid_membership]])
    repository = SqlModelClientMembershipRepository(session)

    sync_client_memberships(repository, client_id, [keep_id, add_id], company_id)

    assert session.deleted == [remove_link]
    assert len(session.added) == 1
    added_link = session.added[0]
    assert isinstance(added_link, ClientMembership)
    assert added_link.client_id == client_id
    assert added_link.membership_id == add_id
    assert added_link.company_id == company_id
