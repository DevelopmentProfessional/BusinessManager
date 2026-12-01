from datetime import datetime
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlmodel import Session, select

from auth import get_current_client
from database import get_session
from models import Client, ClientMembership, Membership, Service

router = APIRouter(prefix="/subscriptions", tags=["subscriptions"])


class SubscriptionRequest(BaseModel):
    membership_id: UUID
    source_type: Optional[str] = "client_portal"
    source_id: Optional[str] = None
    request_notes: Optional[str] = None


class SubscriptionRead(BaseModel):
    id: UUID
    membership_id: UUID
    membership_name: str
    service_id: Optional[UUID] = None
    service_name: Optional[str] = None
    status: str
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    billing_frequency: str
    request_notes: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class SubscriptionOption(BaseModel):
    id: UUID
    name: str
    description: Optional[str] = None
    service_id: Optional[UUID] = None
    service_name: Optional[str] = None
    billing_frequency: str


def _read_subscription(record: ClientMembership, membership: Membership, service: Optional[Service]) -> SubscriptionRead:
    return SubscriptionRead(
        id=record.id,
        membership_id=membership.id,
        membership_name=membership.name,
        service_id=membership.service_id,
        service_name=service.name if service else None,
        status=record.status,
        start_date=record.start_date,
        end_date=record.end_date,
        billing_frequency=record.billing_frequency_override or membership.billing_frequency,
        request_notes=record.request_notes,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


@router.get("/available", response_model=List[SubscriptionOption])
def list_available_subscriptions(
    request: Request,
    current_client: Client = Depends(get_current_client),
    session: Session = Depends(get_session),
):
    memberships = session.exec(
        select(Membership)
        .where(Membership.company_id == current_client.company_id)
        .where(Membership.is_active == True)
        .order_by(Membership.name)
    ).all()
    result = []
    for membership in memberships:
        service = session.get(Service, membership.service_id) if membership.service_id else None
        result.append(SubscriptionOption(
            id=membership.id,
            name=membership.name,
            description=membership.description,
            service_id=membership.service_id,
            service_name=service.name if service else None,
            billing_frequency=membership.billing_frequency,
        ))
    return result


@router.get("", response_model=List[SubscriptionRead])
def list_subscriptions(
    request: Request,
    current_client: Client = Depends(get_current_client),
    session: Session = Depends(get_session),
):
    records = session.exec(
        select(ClientMembership, Membership)
        .where(ClientMembership.client_id == current_client.id)
        .where(ClientMembership.company_id == current_client.company_id)
        .where(ClientMembership.membership_id == Membership.id)
        .order_by(ClientMembership.created_at.desc())
    ).all()
    result = []
    for record, membership in records:
        service = session.get(Service, membership.service_id) if membership.service_id else None
        result.append(_read_subscription(record, membership, service))
    return result


@router.post("", response_model=SubscriptionRead, status_code=status.HTTP_201_CREATED)
def request_subscription(
    body: SubscriptionRequest,
    request: Request,
    current_client: Client = Depends(get_current_client),
    session: Session = Depends(get_session),
):
    membership = session.exec(
        select(Membership)
        .where(Membership.id == body.membership_id)
        .where(Membership.company_id == current_client.company_id)
        .where(Membership.is_active == True)
    ).first()
    if not membership:
        raise HTTPException(status_code=404, detail="Subscription is not available.")

    existing = session.exec(
        select(ClientMembership)
        .where(ClientMembership.client_id == current_client.id)
        .where(ClientMembership.company_id == current_client.company_id)
        .where(ClientMembership.membership_id == membership.id)
        .where(ClientMembership.status.in_(["pending_review", "active"]))
    ).first()
    if existing:
        raise HTTPException(status_code=409, detail="You already have an active or pending subscription request.")

    record = ClientMembership(
        client_id=current_client.id,
        membership_id=membership.id,
        company_id=current_client.company_id,
        status="pending_review",
        source_type=body.source_type or "client_portal",
        source_id=body.source_id,
        request_notes=body.request_notes,
    )
    session.add(record)
    session.commit()
    session.refresh(record)
    service = session.get(Service, membership.service_id) if membership.service_id else None
    return _read_subscription(record, membership, service)
