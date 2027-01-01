from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Query
from fastapi.security import OAuth2PasswordBearer

from app.db import Db
from app.errors import AppError
from app.models import User
from app.services import auth

_bearer = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)


def _unauthenticated() -> AppError:
    return AppError(401, "not_authenticated", "Connexion requise.", {"WWW-Authenticate": "Bearer"})


async def get_token(token: Annotated[str | None, Depends(_bearer)]) -> str:
    if not token:
        raise _unauthenticated()
    return token


Token = Annotated[str, Depends(get_token)]


async def get_current_user(token: Token, db: Db) -> User:
    user = await auth.user_from_token(db, token)
    if user is None:
        raise _unauthenticated()
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


@dataclass
class Pagination:
    limit: Annotated[int, Query(ge=1, le=100)] = 50
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0


Page = Annotated[Pagination, Depends()]
