from datetime import datetime
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, select

from routers.auth import get_current_user, get_current_company_id
from database import get_session
from models import Client, ClientMembership, Membership, Service, User

router = APIRouter(prefix="/subscription-requests", tags=["subscription-requests"])


class SubscriptionAction(BaseModel):
    status: str
    staff_notes: Optional[str] = None


@router.get("")
def list_subscription_requests(
    current_user: User = Depends(get_current_user),
    company_id: str = Depends(get_current_company_id),
    session: Session = Depends(get_session),
):
    records = session.exec(
        select(ClientMembership, Membership, Client)
        .where(ClientMembership.company_id == company_id)
        .where(ClientMembership.status == "pending_review")
        .where(ClientMembership.membership_id == Membership.id)
        .where(ClientMembership.client_id == Client.id)
        .order_by(ClientMembership.created_at)
    ).all()
    result = []
    for record, membership, client in records:
        service = session.get(Service, membership.service_id) if membership.service_id else None
        result.append({
            "id": str(record.id),
            "client_id": str(client.id),
            "client_name": client.name,
            "membership_id": str(membership.id),
            "membership_name": membership.name,
            "service_id": str(service.id) if service else None,
            "service_name": service.name if service else None,
            "status": record.status,
            "request_notes": record.request_notes,
            "created_at": record.created_at.isoformat(),
        })
    return result


@router.patch("/{request_id}")
def update_subscription_request(
    request_id: UUID,
    body: SubscriptionAction,
    current_user: User = Depends(get_current_user),
    company_id: str = Depends(get_current_company_id),
    session: Session = Depends(get_session),
):
    if body.status not in {"active", "rejected", "paused", "cancelled"}:
        raise HTTPException(status_code=422, detail="Invalid subscription request status.")

    record = session.exec(
        select(ClientMembership)
        .where(ClientMembership.id == request_id)
        .where(ClientMembership.company_id == company_id)
    ).first()
    if not record:
        raise HTTPException(status_code=404, detail="Subscription request not found.")

    record.status = body.status
    record.reviewed_at = datetime.utcnow()
    record.reviewed_by = current_user.username
    record.staff_notes = body.staff_notes
    if body.status == "active" and record.start_date is None:
        record.start_date = datetime.utcnow()
    session.add(record)
    session.commit()
    return {"ok": True, "id": str(record.id), "status": record.status}
