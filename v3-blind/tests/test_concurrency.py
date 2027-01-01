"""Requêtes réellement simultanées, chacune sur sa propre connexion PostgreSQL."""

import asyncio
from collections import Counter

from sqlalchemy import text

from tests.conftest import pay, reserve


async def test_rush_never_oversells(new_fan, categories, available):
    fans = await asyncio.gather(*(new_fan() for _ in range(60)))
    responses = await asyncio.gather(*(reserve(f, categories.gold, 3) for f in fans))
    # 100 places par lots de 3 : 33 réservations passent, il reste 1 place.
    assert Counter(r.status_code for r in responses) == {201: 33, 409: 27}
    assert await available(categories.gold) == 1


async def test_parallel_requests_cannot_bypass_the_limit(fan, categories):
    # Sur 3 catégories : le verrou de catégorie seul ne suffirait pas.
    targets = [categories.gold, categories.pit, categories.stands] * 4
    responses = await asyncio.gather(*(reserve(fan, c, 1) for c in targets))
    assert Counter(r.status_code for r in responses) == {201: 4, 409: 8}


async def test_double_click_on_pay_issues_tickets_once(fan, categories):
    reservation = (await reserve(fan, categories.pit, 2)).json()
    responses = await asyncio.gather(*(pay(fan, reservation["id"]) for _ in range(5)))
    assert {r.status_code for r in responses} == {200}
    assert len({r.json()["id"] for r in responses}) == 1
    assert len((await fan.get("/api/v1/tickets")).json()) == 2


async def test_payment_that_waits_past_the_deadline_is_refused(fan, categories, db):
    """Le délai est jugé une fois le verrou obtenu, pas à l'arrivée de la requête."""
    reservation = (await reserve(fan, categories.gold, 1)).json()
    await db.execute(
        text("UPDATE reservations SET expires_at = clock_timestamp() + interval '500 ms'")
    )
    await db.commit()

    await db.execute(
        text("SELECT 1 FROM categories WHERE id = :id FOR UPDATE"), {"id": categories.gold}
    )
    payment = asyncio.create_task(pay(fan, reservation["id"]))
    await asyncio.sleep(0.8)
    assert not payment.done()
    await db.commit()  # libère le verrou, l'échéance est passée

    response = await payment
    assert response.status_code == 409
    assert response.json()["code"] == "reservation_expired"


async def test_blocked_database_answers_503(fan, categories, db):
    await db.execute(text("SELECT 1 FROM categories FOR UPDATE"))
    response = await reserve(fan, categories.gold, 1)
    assert response.status_code == 503
    assert response.headers["retry-after"]
