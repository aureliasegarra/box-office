import logging
from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.errors import AppError
from app.models import LoginFailure, User, UserSession
from app.security import hash_password, hash_token, new_session_token, verify_password

logger = logging.getLogger(__name__)

MAX_LOGIN_FAILURES = 10
LOGIN_FAILURE_WINDOW = timedelta(minutes=15)


async def register(db: AsyncSession, email: str, password: str) -> User:
    user = User(email=email, password_hash=await hash_password(password))
    db.add(user)
    try:
        await db.commit()
    except IntegrityError as exc:
        raise AppError(409, "email_taken", "Un compte existe déjà avec cet email.") from exc
    logger.info("Compte créé user=%s", user.id)
    return user


async def login(db: AsyncSession, email: str, password: str, ip: str) -> str:
    """Renvoie un nouveau jeton de session."""
    failures = await db.scalar(
        select(func.count())
        .select_from(LoginFailure)
        .where(
            LoginFailure.email == email,
            LoginFailure.ip == ip,
            LoginFailure.created_at > func.now() - LOGIN_FAILURE_WINDOW,
        )
    )
    if failures >= MAX_LOGIN_FAILURES:
        raise AppError(
            429,
            "too_many_attempts",
            "Trop de tentatives de connexion, réessayez plus tard.",
            {"Retry-After": str(int(LOGIN_FAILURE_WINDOW.total_seconds()))},
        )
    user = await db.scalar(select(User).where(User.email == email))
    await db.commit()  # rend la connexion au pool pendant le calcul d'Argon2

    if not await verify_password(user.password_hash if user else None, password):
        await db.execute(
            delete(LoginFailure).where(LoginFailure.created_at < func.now() - LOGIN_FAILURE_WINDOW)
        )
        db.add(LoginFailure(email=email, ip=ip))
        await db.commit()
        raise AppError(401, "bad_credentials", "Email ou mot de passe incorrect.")

    token = new_session_token()
    lifetime = timedelta(hours=get_settings().session_hours)
    await db.execute(delete(LoginFailure).where(LoginFailure.email == email, LoginFailure.ip == ip))
    await db.execute(
        delete(UserSession).where(
            UserSession.user_id == user.id, UserSession.expires_at <= func.now()
        )
    )
    db.add(
        UserSession(token_hash=hash_token(token), user_id=user.id, expires_at=func.now() + lifetime)
    )
    await db.commit()
    return token


async def user_from_token(db: AsyncSession, token: str) -> User | None:
    return await db.scalar(
        select(User)
        .join(UserSession, UserSession.user_id == User.id)
        .where(UserSession.token_hash == hash_token(token), UserSession.expires_at > func.now())
    )


async def logout(db: AsyncSession, token: str) -> None:
    await db.execute(delete(UserSession).where(UserSession.token_hash == hash_token(token)))
    await db.commit()
