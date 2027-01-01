"""Réservation et paiement : tout ce qui touche au stock de places.

Concurrence. Chaque opération qui modifie le stock verrouille, toujours dans cet ordre :
  1. la ligne du fan       -> ses propres requêtes simultanées ne dépassent pas 4 places ;
  2. la ligne de catégorie -> deux fans ne prennent pas la même dernière place.
L'ordre constant évite les interblocages. L'heure est lue APRÈS les verrous, sur l'horloge
de la base (clock_timestamp, et non now() qui est figée au début de la transaction) : une
réservation ne peut donc pas être à la fois « expirée » pour l'un et « payable » pour l'autre.
"""

import logging
import uuid
from datetime import datetime, timedelta

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import contains_eager, joinedload

from app.errors import AppError
from app.models import (
    MAX_SEATS_PER_CONCERT,
    Category,
    Concert,
    Payment,
    Reservation,
    Ticket,
    User,
)
from app.security import new_ticket_code

logger = logging.getLogger(__name__)

HOLD_DURATION = timedelta(minutes=10)


def holds_seats(at: datetime | ColumnElement[datetime]) -> ColumnElement[bool]:
    """Vrai si la réservation occupe des places : payée, ou pas encore expirée."""
    return or_(Reservation.paid_at.is_not(None), Reservation.expires_at > at)


async def db_clock(db: AsyncSession) -> datetime:
    return await db.scalar(select(func.clock_timestamp()))


async def _lock_user(db: AsyncSession, user_id: uuid.UUID) -> None:
    await db.execute(select(User.id).where(User.id == user_id).with_for_update(key_share=True))


async def _lock_category(db: AsyncSession, category_id: int) -> Category | None:
    return await db.scalar(
        select(Category)
        .join(Category.concert)
        .options(contains_eager(Category.concert))
        .where(Category.id == category_id)
        .with_for_update(of=Category, key_share=True)
    )


async def reserve(
    db: AsyncSession, user_id: uuid.UUID, category_id: int, quantity: int
) -> Reservation:
    await _lock_user(db, user_id)
    category = await _lock_category(db, category_id)
    if category is None:
        raise AppError(404, "category_not_found", "Catégorie introuvable.")
    now = await db_clock(db)
    if category.concert.starts_at <= now:
        raise AppError(409, "sales_closed", "Ce concert a déjà commencé.")

    seats = func.coalesce(func.sum(Reservation.quantity), 0)
    already_mine = await db.scalar(
        select(seats)
        .join(Reservation.category)
        .where(
            Reservation.user_id == user_id,
            Category.concert_id == category.concert_id,
            holds_seats(now),
        )
    )
    if already_mine + quantity > MAX_SEATS_PER_CONCERT:
        raise AppError(
            409,
            "seat_limit_exceeded",
            f"Maximum {MAX_SEATS_PER_CONCERT} places par concert, "
            f"vous en avez déjà {already_mine}.",
        )

    taken = await db.scalar(
        select(seats).where(Reservation.category_id == category_id, holds_seats(now))
    )
    available = category.capacity - taken
    if quantity > available:
        raise AppError(
            409,
            "not_enough_seats",
            f"Plus assez de places dans cette catégorie ({available} restante(s)).",
        )

    reservation = Reservation(
        user_id=user_id,
        category=category,
        quantity=quantity,
        unit_price_cents=category.price_cents,
        created_at=now,
        expires_at=now + HOLD_DURATION,
    )
    db.add(reservation)
    await db.commit()
    logger.info(
        "Réservation créée id=%s category=%s quantity=%s", reservation.id, category_id, quantity
    )
    return reservation


async def pay(
    db: AsyncSession, user_id: uuid.UUID, reservation_id: uuid.UUID
) -> tuple[Payment, list[Ticket]]:
    """Encaisse la réservation et émet les billets, en une seule transaction.

    Rejouer l'appel sur une réservation déjà payée renvoie les mêmes billets.
    """
    await _lock_user(db, user_id)
    reservation = await get_reservation(db, user_id, reservation_id)

    if reservation.paid_at is None:
        await _lock_category(db, reservation.category_id)
        now = await db_clock(db)
        if reservation.expires_at <= now:
            raise AppError(
                409, "reservation_expired", "Réservation expirée, les places ont été libérées."
            )
        # Paiement simulé, toujours accepté.
        reservation.paid_at = now
        db.add(
            Payment(
                reservation_id=reservation.id,
                amount_cents=reservation.total_cents,
                created_at=now,
            )
        )
        db.add_all(
            Ticket(reservation_id=reservation.id, code=new_ticket_code())
            for _ in range(reservation.quantity)
        )
        await db.commit()
        logger.info(
            "Réservation payée id=%s amount_cents=%s", reservation.id, reservation.total_cents
        )

    payment = await db.scalar(select(Payment).where(Payment.reservation_id == reservation.id))
    tickets = await db.scalars(_tickets_of(user_id).where(Reservation.id == reservation.id))
    return payment, list(tickets)


async def get_reservation(
    db: AsyncSession, user_id: uuid.UUID, reservation_id: uuid.UUID
) -> Reservation:
    reservation = await db.scalar(_reservations_of(user_id).where(Reservation.id == reservation_id))
    if reservation is None:
        # Même réponse si elle appartient à un autre fan : on ne révèle pas son existence.
        raise AppError(404, "reservation_not_found", "Réservation introuvable.")
    return reservation


async def list_reservations(
    db: AsyncSession, user_id: uuid.UUID, limit: int, offset: int
) -> list[Reservation]:
    query = _reservations_of(user_id).order_by(Reservation.created_at.desc(), Reservation.id)
    return list(await db.scalars(query.limit(limit).offset(offset)))


async def list_tickets(
    db: AsyncSession, user_id: uuid.UUID, limit: int, offset: int
) -> list[Ticket]:
    query = _tickets_of(user_id).order_by(Concert.starts_at, Ticket.id)
    return list(await db.scalars(query.limit(limit).offset(offset)))


async def get_ticket(db: AsyncSession, user_id: uuid.UUID, ticket_id: uuid.UUID) -> Ticket:
    ticket = await db.scalar(_tickets_of(user_id).where(Ticket.id == ticket_id))
    if ticket is None:
        raise AppError(404, "ticket_not_found", "Billet introuvable.")
    return ticket


# Toute lecture passe par ces deux requêtes, filtrées sur le fan connecté.
def _reservations_of(user_id: uuid.UUID):
    return (
        select(Reservation)
        .where(Reservation.user_id == user_id)
        .options(joinedload(Reservation.category).joinedload(Category.concert))
    )


def _tickets_of(user_id: uuid.UUID):
    return (
        select(Ticket)
        .join(Ticket.reservation)
        .join(Reservation.category)
        .join(Category.concert)
        .where(Reservation.user_id == user_id)
        .options(
            contains_eager(Ticket.reservation)
            .contains_eager(Reservation.category)
            .contains_eager(Category.concert)
        )
    )
