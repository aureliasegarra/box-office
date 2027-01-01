import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.db import engine
from app.errors import register_error_handlers
from app.routers import auth, concerts, health, reservations, tickets

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
    await engine.dispose()


app = FastAPI(title="Billetterie", version="1.0.0", lifespan=lifespan)
register_error_handlers(app)
app.include_router(health.router)
for module in (auth, concerts, reservations, tickets):
    app.include_router(module.router, prefix="/api/v1")
