import uuid
from datetime import datetime

from fastapi import APIRouter

from app.db import Db
from app.models import Reservation
from app.routers.deps import CurrentUser, Page
from app.routers.tickets import ticket_out
from app.schemas import ConcertOut, PaymentOut, ReservationIn, ReservationOut, ReservationStatus
from app.services import booking

router = APIRouter(prefix="/reservations", tags=["Réservations"])


def reservation_out(reservation: Reservation, now: datetime) -> ReservationOut:
    if reservation.paid_at:
        status = ReservationStatus.PAID
    elif reservation.expires_at <= now:
        status = ReservationStatus.EXPIRED
    else:
        status = ReservationStatus.PENDING
    return ReservationOut(
        id=reservation.id,
        status=status,
        concert=ConcertOut.model_validate(reservation.category.concert, from_attributes=True),
        category=reservation.category.name,
        quantity=reservation.quantity,
        unit_price_cents=reservation.unit_price_cents,
        total_cents=reservation.total_cents,
        created_at=reservation.created_at,
        expires_at=reservation.expires_at,
        paid_at=reservation.paid_at,
    )


@router.post("", status_code=201, summary="Bloquer 1 à 4 places pendant 10 minutes")
async def create_reservation(body: ReservationIn, user: CurrentUser, db: Db) -> ReservationOut:
    reservation = await booking.reserve(db, user.id, body.category_id, body.quantity)
    return reservation_out(reservation, reservation.created_at)


@router.get("", summary="Mes réservations")
async def list_reservations(user: CurrentUser, db: Db, page: Page) -> list[ReservationOut]:
    reservations = await booking.list_reservations(db, user.id, page.limit, page.offset)
    now = await booking.db_clock(db)
    return [reservation_out(r, now) for r in reservations]


@router.get("/{reservation_id}", summary="Une de mes réservations")
async def get_reservation(reservation_id: uuid.UUID, user: CurrentUser, db: Db) -> ReservationOut:
    reservation = await booking.get_reservation(db, user.id, reservation_id)
    return reservation_out(reservation, await booking.db_clock(db))


@router.post("/{reservation_id}/payment", summary="Payer (simulé) et recevoir ses billets")
async def pay_reservation(reservation_id: uuid.UUID, user: CurrentUser, db: Db) -> PaymentOut:
    payment, tickets = await booking.pay(db, user.id, reservation_id)
    return PaymentOut(
        id=payment.id,
        reservation_id=payment.reservation_id,
        amount_cents=payment.amount_cents,
        paid_at=payment.created_at,
        tickets=[ticket_out(t) for t in tickets],
    )
