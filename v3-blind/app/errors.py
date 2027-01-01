import logging

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

logger = logging.getLogger(__name__)

# lock_not_available, query_canceled (statement_timeout)
OVERLOAD_SQLSTATES = {"55P03", "57014"}


class AppError(Exception):
    """Erreur métier, renvoyée au client avec un code stable et un message lisible."""

    def __init__(
        self, status: int, code: str, message: str, headers: dict[str, str] | None = None
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.headers = headers


def _response(error: AppError) -> JSONResponse:
    return JSONResponse(
        {"code": error.code, "detail": error.message}, error.status, headers=error.headers
    )


def _overloaded() -> JSONResponse:
    return _response(
        AppError(503, "overloaded", "Service très sollicité, réessayez.", {"Retry-After": "2"})
    )


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def on_app_error(_: Request, exc: AppError) -> JSONResponse:
        return _response(exc)

    @app.exception_handler(RequestValidationError)
    async def on_validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        # On retire la valeur reçue : elle peut contenir un mot de passe.
        errors = [{k: e[k] for k in ("type", "loc", "msg")} for e in exc.errors()]
        return JSONResponse(
            {"code": "validation_error", "detail": jsonable_encoder(errors)}, status_code=422
        )

    @app.exception_handler(PoolTimeoutError)
    async def on_pool_timeout(_: Request, exc: PoolTimeoutError) -> JSONResponse:
        logger.warning("Plus de connexion disponible vers la base")
        return _overloaded()

    @app.exception_handler(DBAPIError)
    async def on_db_error(_: Request, exc: DBAPIError) -> JSONResponse:
        if getattr(exc.orig, "sqlstate", None) in OVERLOAD_SQLSTATES:
            logger.warning("Délai dépassé dans la base")
            return _overloaded()
        raise exc
