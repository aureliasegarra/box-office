import re
from datetime import datetime, timedelta

import pytest
from sqlalchemy import text

from tests.conftest import pay, reserve

UNKNOWN_ID = "00000000-0000-0000-0000-000000000000"


async def test_full_journey(fan, categories, available):
    response = await reserve(fan, categories.gold, 3)
    assert response.status_code == 201
    reservation = response.json()
    assert reservation["status"] == "pending"
    assert reservation["category"] == "Carré or"
    assert reservation["total_cents"] == 3 * reservation["unit_price_cents"]
    held_for = datetime.fromisoformat(reservation["expires_at"]) - datetime.fromisoformat(
        reservation["created_at"]
    )
    assert held_for == timedelta(minutes=10)
    assert await available(categories.gold) == 97
    assert (await fan.get("/api/v1/tickets")).json() == []

    payment = await pay(fan, reservation["id"])
    assert payment.status_code == 200
    assert payment.json()["amount_cents"] == reservation["total_cents"]
    tickets = payment.json()["tickets"]
    assert len({t["code"] for t in tickets}) == 3
    assert all(re.fullmatch(r"([0-9A-Z]{4}-){3}[0-9A-Z]{4}", t["code"]) for t in tickets)

    mine = (await fan.get("/api/v1/tickets")).json()
    assert sorted(t["code"] for t in mine) == sorted(t["code"] for t in tickets)
    assert (await fan.get(f"/api/v1/tickets/{mine[0]['id']}")).json() == mine[0]
    assert (await fan.get(f"/api/v1/reservations/{reservation['id']}")).json()["status"] == "paid"
    assert await available(categories.gold) == 97


@pytest.mark.parametrize("quantity", [0, -1, 5, 1.5, "2", None, True])
async def test_invalid_quantity(fan, categories, quantity):
    assert (await reserve(fan, categories.pit, quantity)).status_code == 422


@pytest.mark.parametrize(("category_id", "status"), [(999, 404), (0, 422), (2**40, 422)])
async def test_unknown_category(fan, category_id, status):
    assert (await reserve(fan, category_id)).status_code == status


async def test_limit_covers_the_whole_concert_paid_or_not(fan, categories, available):
    first = (await reserve(fan, categories.gold, 2)).json()
    await pay(fan, first["id"])
    assert (await reserve(fan, categories.pit, 1)).status_code == 201

    refused = await reserve(fan, categories.stands, 2)
    assert refused.status_code == 409
    assert refused.json()["code"] == "seat_limit_exceeded"
    assert await available(categories.stands) == 5000
    assert (await reserve(fan, categories.stands, 1)).status_code == 201


async def test_limit_is_per_concert(fan, categories, db):
    await db.execute(
        text("INSERT INTO concerts (title, venue, starts_at) VALUES ('B', 'B', now() + '1 day')")
    )
    other = await db.scalar(
        text(
            "INSERT INTO categories (concert_id, name, price_cents, capacity) "
            "SELECT max(id), 'Unique', 1000, 10 FROM concerts RETURNING id"
        )
    )
    await db.commit()
    assert (await reserve(fan, categories.pit, 4)).status_code == 201
    assert (await reserve(fan, other, 4)).status_code == 201


async def test_expired_reservation_frees_seats_and_limit(fan, categories, available, expire):
    reservation = (await reserve(fan, categories.gold, 4)).json()
    await expire(reservation["id"])

    assert await available(categories.gold) == 100
    path = f"/api/v1/reservations/{reservation['id']}"
    assert (await fan.get(path)).json()["status"] == "expired"
    refused = await pay(fan, reservation["id"])
    assert refused.status_code == 409
    assert refused.json()["code"] == "reservation_expired"
    assert (await fan.get("/api/v1/tickets")).json() == []
    assert (await reserve(fan, categories.gold, 4)).status_code == 201


async def test_paid_reservation_never_expires(fan, categories, available, expire):
    reservation = (await reserve(fan, categories.gold, 4)).json()
    await pay(fan, reservation["id"])
    await expire(reservation["id"])
    assert await available(categories.gold) == 96
    assert (await reserve(fan, categories.gold, 1)).status_code == 409


async def test_sold_out_category(fan, categories, db):
    await db.execute(text("UPDATE categories SET capacity = 2 WHERE name = 'Carré or'"))
    await db.commit()
    refused = await reserve(fan, categories.gold, 3)
    assert refused.status_code == 409
    assert refused.json()["code"] == "not_enough_seats"
    assert (await reserve(fan, categories.gold, 2)).status_code == 201


async def test_paying_twice_returns_the_same_tickets(fan, categories):
    reservation = (await reserve(fan, categories.pit, 2)).json()
    first = (await pay(fan, reservation["id"])).json()
    second = (await pay(fan, reservation["id"])).json()
    assert first["id"] == second["id"]
    assert {t["id"] for t in first["tickets"]} == {t["id"] for t in second["tickets"]}
    assert len((await fan.get("/api/v1/tickets")).json()) == 2


async def test_price_is_frozen_when_reserving(fan, categories, db):
    reservation = (await reserve(fan, categories.pit, 2)).json()
    await db.execute(text("UPDATE categories SET price_cents = price_cents * 10"))
    await db.commit()
    payment = (await pay(fan, reservation["id"])).json()
    assert payment["amount_cents"] == reservation["total_cents"]


async def test_fans_cannot_see_or_pay_for_each_other(new_fan, categories):
    alice, bob = await new_fan(), await new_fan()
    unpaid = (await reserve(alice, categories.pit, 1)).json()
    paid = (await reserve(alice, categories.pit, 1)).json()
    ticket = (await pay(alice, paid["id"])).json()["tickets"][0]

    assert (await bob.get("/api/v1/reservations")).json() == []
    assert (await bob.get("/api/v1/tickets")).json() == []
    assert (await bob.get(f"/api/v1/tickets/{ticket['id']}")).status_code == 404
    assert (await pay(bob, unpaid["id"])).status_code == 404
    assert (await pay(bob, paid["id"])).status_code == 404
    hidden = await bob.get(f"/api/v1/reservations/{unpaid['id']}")
    unknown = await bob.get(f"/api/v1/reservations/{UNKNOWN_ID}")
    assert hidden.status_code == unknown.status_code == 404
    assert hidden.json() == unknown.json()


async def test_reservations_are_listed_newest_first_and_paginated(fan, categories):
    ids = [(await reserve(fan, categories.pit, 1)).json()["id"] for _ in range(3)]
    listed = (await fan.get("/api/v1/reservations")).json()
    assert [r["id"] for r in listed] == ids[::-1]
    page = (await fan.get("/api/v1/reservations?limit=1&offset=1")).json()
    assert [r["id"] for r in page] == [ids[1]]
