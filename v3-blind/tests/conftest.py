import itertools
from dataclasses import dataclass

import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.config import get_settings
from app.db import SessionLocal
from app.main import app
from app.models import Base
from app.seed import seed

PASSWORD = "correct-horse-battery"
_numbers = itertools.count()


@pytest.fixture(scope="session")
def alembic_config() -> Config:
    return Config("alembic.ini")


@pytest.fixture(scope="session", autouse=True)
def schema(alembic_config):
    # Les tests vident les tables : on refuse toute base qui n'est pas dédiée aux tests.
    assert get_settings().postgres_db.endswith("_test")
    command.upgrade(alembic_config, "head")


@pytest.fixture(autouse=True)
async def clean_db(schema):
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    async with SessionLocal() as session:
        await session.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
        await session.commit()
        await seed(session)


@pytest.fixture
async def db():
    async with SessionLocal() as session:
        yield session


def new_client(**kwargs) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app), base_url="http://test", **kwargs)


@pytest.fixture
async def anonymous():
    async with new_client() as client:
        yield client


@pytest.fixture
async def new_fan():
    """Fabrique de clients HTTP, chacun connecté avec son propre compte."""
    clients = []

    async def make() -> AsyncClient:
        client = new_client()
        clients.append(client)
        email = f"fan{next(_numbers)}@example.com"
        account = {"email": email, "password": PASSWORD}
        assert (await client.post("/api/v1/auth/register", json=account)).status_code == 201
        login = await client.post(
            "/api/v1/auth/login", data={"username": email, "password": PASSWORD}
        )
        client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
        return client

    yield make
    for client in clients:
        await client.aclose()


@pytest.fixture
async def fan(new_fan):
    return await new_fan()


@dataclass
class Categories:
    gold: int
    pit: int
    stands: int


@pytest.fixture
async def categories(anonymous) -> Categories:
    concert = (await anonymous.get("/api/v1/concerts/1")).json()
    return Categories(*(c["id"] for c in concert["categories"]))


@pytest.fixture
def available(anonymous):
    async def get(category_id: int) -> int:
        concert = (await anonymous.get("/api/v1/concerts/1")).json()
        return next(c["available"] for c in concert["categories"] if c["id"] == category_id)

    return get


@pytest.fixture
def expire(db):
    """Fait comme si les 10 minutes de blocage étaient écoulées."""

    async def run(reservation_id: str) -> None:
        await db.execute(
            text("UPDATE reservations SET expires_at = clock_timestamp() WHERE id = :id"),
            {"id": reservation_id},
        )
        await db.commit()

    return run


async def reserve(client: AsyncClient, category_id: int, quantity: int = 1):
    return await client.post(
        "/api/v1/reservations", json={"category_id": category_id, "quantity": quantity}
    )


async def pay(client: AsyncClient, reservation_id: str):
    return await client.post(f"/api/v1/reservations/{reservation_id}/payment")
