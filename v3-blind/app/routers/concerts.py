from typing import Annotated

from fastapi import APIRouter, Path

from app.db import Db
from app.routers.deps import Page
from app.schemas import CategoryOut, ConcertDetailOut, ConcertOut
from app.services import catalog

router = APIRouter(prefix="/concerts", tags=["Concerts"])


@router.get("", summary="Lister les concerts à venir")
async def list_concerts(db: Db, page: Page) -> list[ConcertOut]:
    concerts = await catalog.list_upcoming(db, page.limit, page.offset)
    return [ConcertOut.model_validate(c, from_attributes=True) for c in concerts]


@router.get("/{concert_id}", summary="Détail d'un concert et places restantes")
async def get_concert(
    concert_id: Annotated[int, Path(ge=1, le=2**31 - 1)], db: Db
) -> ConcertDetailOut:
    concert, categories = await catalog.get_with_availability(db, concert_id)
    return ConcertDetailOut(
        id=concert.id,
        title=concert.title,
        venue=concert.venue,
        starts_at=concert.starts_at,
        categories=[
            CategoryOut(
                id=category.id,
                name=category.name,
                price_cents=category.price_cents,
                capacity=category.capacity,
                available=available,
            )
            for category, available in categories
        ],
    )
