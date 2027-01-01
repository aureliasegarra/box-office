import logging

from fastapi import APIRouter
from sqlalchemy import text

from app.db import Db
from app.errors import AppError

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/health", tags=["Supervision"])


@router.get("/live", summary="Le processus répond")
async def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready", summary="L'API peut joindre sa base")
async def ready(db: Db) -> dict[str, str]:
    try:
        await db.execute(text("SELECT 1"))
    except Exception as exc:
        logger.exception("Base de données injoignable")
        raise AppError(503, "database_unavailable", "Base de données injoignable.") from exc
    return {"status": "ok"}
