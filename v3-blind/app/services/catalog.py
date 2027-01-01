from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import AppError
from app.models import Category, Concert, Reservation
from app.services.booking import holds_seats


async def list_upcoming(db: AsyncSession, limit: int, offset: int) -> list[Concert]:
    return list(
        await db.scalars(
            select(Concert)
            .where(Concert.starts_at > func.now())
            .order_by(Concert.starts_at, Concert.id)
            .limit(limit)
            .offset(offset)
        )
    )


async def get_with_availability(
    db: AsyncSession, concert_id: int
) -> tuple[Concert, list[tuple[Category, int]]]:
    """Le concert et, pour chaque catégorie, son nombre de places restantes."""
    concert = await db.get(Concert, concert_id)
    if concert is None:
        raise AppError(404, "concert_not_found", "Concert introuvable.")
    taken = (
        select(func.coalesce(func.sum(Reservation.quantity), 0))
        .where(Reservation.category_id == Category.id, holds_seats(func.now()))
        .scalar_subquery()
    )
    rows = await db.execute(
        select(Category, Category.capacity - taken)
        .where(Category.concert_id == concert_id)
        .order_by(Category.id)
    )
    return concert, [(category, available) for category, available in rows]
