"""Données de départ. Sans effet si la base contient déjà un concert."""

import asyncio
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import SessionLocal, engine
from app.models import Category, Concert


async def seed(db: AsyncSession) -> None:
    if await db.scalar(select(Concert.id).limit(1)):
        return
    paris = ZoneInfo("Europe/Paris")
    day = (datetime.now(paris) + timedelta(days=180)).date()
    db.add(
        Concert(
            title="Les Marées Électriques - Tournée Grand Large",
            venue="Arena du Phare, Nantes",
            starts_at=datetime.combine(day, time(20), paris),
            categories=[
                Category(name="Carré or", price_cents=15000, capacity=100),
                Category(name="Fosse", price_cents=5500, capacity=4900),
                Category(name="Gradins", price_cents=4500, capacity=5000),
            ],
        )
    )
    await db.commit()


async def main() -> None:
    async with SessionLocal() as db:
        await seed(db)
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
