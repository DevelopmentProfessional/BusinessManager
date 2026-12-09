from types import SimpleNamespace
from uuid import uuid4

import pytest

from application.service_memberships import sync_service_subscription_membership
from domain.service_memberships import subscription_billing_frequency
from infrastructure.service_memberships import SqlModelServiceMembershipRepository
from models import Membership


class FakeResult:
    def __init__(self, value):
        self.value = value

    def first(self):
        return self.value


class FakeRepository:
    def __init__(self):
        self.deactivated = []
        self.upserted = []

    def deactivate_for_service(self, service_id, company_id):
        self.deactivated.append((service_id, company_id))

    def upsert_for_service(self, service, company_id, billing_frequency):
        self.upserted.append((service, company_id, billing_frequency))


class FakeSession:
    def __init__(self, existing=None):
        self.existing = existing
        self.added = []

    def exec(self, _statement):
        return FakeResult(self.existing)

    def add(self, record):
        self.added.append(record)


@pytest.mark.parametrize(
    ("unit", "count", "expected"),
    [
        ("day", 1, "daily"),
        ("week", 1, "weekly"),
        ("month", 1, "monthly"),
        ("year", 1, "yearly"),
        ("month", 3, "custom"),
    ],
)
def test_subscription_billing_frequency_policy(unit, count, expected):
    assert subscription_billing_frequency(unit, count) == expected


def test_non_subscription_services_deactivate_existing_offering():
    service_id = uuid4()
    service = SimpleNamespace(id=service_id, sale_type="one_time")
    repository = FakeRepository()

    sync_service_subscription_membership(repository, service, "company-a")

    assert repository.deactivated == [(service_id, "company-a")]
    assert repository.upserted == []


def test_subscription_services_upsert_with_normalized_frequency():
    service = SimpleNamespace(
        id=uuid4(),
        sale_type="subscription",
        subscription_interval_count=1,
        subscription_interval_unit="year",
    )
    repository = FakeRepository()

    sync_service_subscription_membership(repository, service, "company-a")

    assert repository.deactivated == []
    assert repository.upserted == [(service, "company-a", "yearly")]


def test_sqlmodel_repository_creates_service_membership_without_committing():
    service_id = uuid4()
    service = SimpleNamespace(
        id=service_id,
        name="Monthly support",
        description="Service description",
        price=12.5,
    )
    session = FakeSession()
    repository = SqlModelServiceMembershipRepository(session)

    repository.upsert_for_service(service, "company-a", "monthly")

    assert len(session.added) == 1
    membership = session.added[0]
    assert isinstance(membership, Membership)
    assert membership.name == "Monthly support"
    assert membership.billing_frequency == "monthly"
    assert membership.service_id == service_id
    assert membership.company_id == "company-a"
    assert membership.is_active is True


def test_sqlmodel_repository_updates_existing_membership_without_committing():
    service_id = uuid4()
    existing = Membership(
        name="Old name",
        description="Old description",
        price=5,
        billing_frequency="monthly",
        service_id=service_id,
        company_id="company-a",
        is_active=False,
    )
    service = SimpleNamespace(
        id=service_id,
        name="Updated name",
        description="Updated description",
        price=9,
    )
    session = FakeSession(existing)
    repository = SqlModelServiceMembershipRepository(session)

    repository.upsert_for_service(service, "company-a", "yearly")

    assert session.added == [existing]
    assert existing.name == "Updated name"
    assert existing.description == "Updated description"
    assert existing.price == 9
    assert existing.billing_frequency == "yearly"
    assert existing.is_active is True


def test_isud_compatibility_helper_uses_repository_for_deactivation():
    from routers import isud

    existing = Membership(
        name="Subscription",
        price=5,
        billing_frequency="monthly",
        service_id=uuid4(),
        company_id="company-a",
        is_active=True,
    )
    session = FakeSession(existing)
    service = SimpleNamespace(id=existing.service_id, sale_type="one_time")

    isud._sync_service_subscription_membership(session, service, "company-a")

    assert existing.is_active is False
    assert session.added == [existing]
