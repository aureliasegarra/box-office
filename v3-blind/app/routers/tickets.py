import uuid

from fastapi import APIRouter

from app.db import Db
from app.models import Ticket
from app.routers.deps import CurrentUser, Page
from app.schemas import ConcertOut, TicketOut
from app.services import booking

router = APIRouter(prefix="/tickets", tags=["Billets"])


def ticket_out(ticket: Ticket) -> TicketOut:
    category = ticket.reservation.category
    return TicketOut(
        id=ticket.id,
        code=ticket.code,
        reservation_id=ticket.reservation_id,
        concert=ConcertOut.model_validate(category.concert, from_attributes=True),
        category=category.name,
    )


@router.get("", summary="Mes billets")
async def list_tickets(user: CurrentUser, db: Db, page: Page) -> list[TicketOut]:
    return [ticket_out(t) for t in await booking.list_tickets(db, user.id, page.limit, page.offset)]


@router.get("/{ticket_id}", summary="Un de mes billets")
async def get_ticket(ticket_id: uuid.UUID, user: CurrentUser, db: Db) -> TicketOut:
    return ticket_out(await booking.get_ticket(db, user.id, ticket_id))
