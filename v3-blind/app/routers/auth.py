from typing import Annotated

from fastapi import APIRouter, Form, Request, Response

from app.config import get_settings
from app.db import Db
from app.routers.deps import CurrentUser, Token
from app.schemas import LoginForm, Registration, TokenOut, UserOut
from app.services import auth

router = APIRouter(prefix="/auth", tags=["Compte"])


@router.post("/register", status_code=201, summary="Créer un compte")
async def register(body: Registration, db: Db) -> UserOut:
    user = await auth.register(db, body.email, body.password)
    return UserOut(id=user.id, email=user.email, created_at=user.created_at)


@router.post("/login", summary="Se connecter")
async def login(
    form: Annotated[LoginForm, Form()], request: Request, response: Response, db: Db
) -> TokenOut:
    ip = request.client.host if request.client else "unknown"
    token = await auth.login(db, form.username, form.password, ip)
    response.headers["Cache-Control"] = "no-store"
    return TokenOut(access_token=token, expires_in=get_settings().session_hours * 3600)


@router.post("/logout", status_code=204, summary="Se déconnecter")
async def logout(token: Token, _: CurrentUser, db: Db) -> None:
    await auth.logout(db, token)


@router.get("/me", summary="Mon compte")
async def me(user: CurrentUser) -> UserOut:
    return UserOut(id=user.id, email=user.email, created_at=user.created_at)
