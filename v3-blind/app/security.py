import hashlib
import secrets

from anyio import CapacityLimiter, to_thread
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

# Argon2id, paramètres recommandés par l'OWASP.
_hasher = PasswordHasher(time_cost=2, memory_cost=19 * 1024, parallelism=1)
# Comparé quand l'email est inconnu, pour que la réponse prenne le même temps.
_DUMMY_HASH = _hasher.hash(secrets.token_hex())
# Le hachage est coûteux : on borne le CPU et la mémoire qu'il peut prendre.
_limiter = CapacityLimiter(4)

# Sans I, L, O ni U, pour rester lisible à l'oral et sur papier.
_CODE_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


async def hash_password(password: str) -> str:
    return await to_thread.run_sync(_hasher.hash, password, limiter=_limiter)


async def verify_password(password_hash: str | None, password: str) -> bool:
    def verify() -> bool:
        try:
            _hasher.verify(password_hash or _DUMMY_HASH, password)
        except VerifyMismatchError:
            return False
        return password_hash is not None

    return await to_thread.run_sync(verify, limiter=_limiter)


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def new_ticket_code() -> str:
    """16 caractères aléatoires (80 bits) : XXXX-XXXX-XXXX-XXXX, impossible à deviner."""
    chars = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(16))
    return "-".join(chars[i : i + 4] for i in range(0, 16, 4))
