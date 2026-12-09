"""SQLModel catalog adapter for client checkout items."""

from typing import Optional
from uuid import UUID

from sqlmodel import Session, select

from models import Inventory, Service


class SqlModelCheckoutCatalogRepository:
    def __init__(self, session: Session):
        self._session = session

    def product(self, item_id: UUID, company_id: Optional[str]) -> Optional[Inventory]:
        return self._session.exec(
            select(Inventory).where(
                Inventory.id == item_id,
                Inventory.company_id == company_id,
            )
        ).first()

    def service(self, item_id: UUID, company_id: Optional[str]) -> Optional[Service]:
        return self._session.exec(
            select(Service).where(
                Service.id == item_id,
                Service.company_id == company_id,
            )
        ).first()
