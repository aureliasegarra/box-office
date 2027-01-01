import pytest
from alembic import command
from sqlalchemy import text

from app.models import Concert
from app.seed import seed
from tests.conftest import reserve


async def test_seeded_concert(anonymous):
    concerts = (await anonymous.get("/api/v1/concerts")).json()
    assert len(concerts) == 1
    detail = (await anonymous.get(f"/api/v1/concerts/{concerts[0]['id']}")).json()
    assert detail["venue"] and detail["starts_at"]
    assert [(c["name"], c["capacity"], c["available"]) for c in detail["categories"]] == [
        ("Carré or", 100, 100),
        ("Fosse", 4900, 4900),
        ("Gradins", 5000, 5000),
    ]
    assert all(c["price_cents"] > 0 for c in detail["categories"])


async def test_seed_can_run_again(db, anonymous):
    await seed(db)
    assert len((await anonymous.get("/api/v1/concerts")).json()) == 1


async def test_past_concert_is_not_listed_nor_bookable(anonymous, fan, categories, db):
    await db.execute(text("UPDATE concerts SET starts_at = now()"))
    await db.commit()
    assert (await anonymous.get("/api/v1/concerts")).json() == []
    response = await reserve(fan, categories.pit)
    assert response.status_code == 409
    assert response.json()["code"] == "sales_closed"


@pytest.mark.parametrize(("concert_id", "status"), [(999, 404), (2**40, 422), ("abc", 422)])
async def test_unknown_concert(anonymous, concert_id, status):
    assert (await anonymous.get(f"/api/v1/concerts/{concert_id}")).status_code == status


async def test_health(anonymous):
    assert (await anonymous.get("/health/live")).status_code == 200
    assert (await anonymous.get("/health/ready")).status_code == 200


def test_migrations_match_models(alembic_config):
    assert Concert.metadata.tables
    command.check(alembic_config)
