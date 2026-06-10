from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import get_settings
from app.core.exceptions import AuthError, ConflictError, ValidationError
from app.core.security import (
    create_access_token,
    create_refresh_token,
    hash_password,
    verify_password,
)
from app.crud.user import user_crud
from app.models.user import User

# Tiny built-in breached/common list for the MVP. A real deploy swaps in a
# proper check (e.g. HaveIBeenPwned k-anonymity range API).
_COMMON_PASSWORDS = {"password", "12345678", "qwertyui", "password1", "11111111", "letmein1"}

_REVOKED_PREFIX = "revoked_refresh:"


def _check_password_policy(password: str) -> None:
    if len(password) < 8:
        raise ValidationError("Password must be at least 8 characters.")
    if password.lower() in _COMMON_PASSWORDS:
        raise ValidationError("Password is too common.")
    classes = sum([
        any(c.islower() for c in password),
        any(c.isupper() for c in password),
        any(c.isdigit() for c in password),
        any(not c.isalnum() for c in password),
    ])
    if classes < 3:
        raise ValidationError("Password must mix upper, lower, digits, and symbols.")


async def register(session: AsyncSession, email: str, password: str) -> User:
    _check_password_policy(password)
    existing = await user_crud.get_by_email(session, email)
    if existing is not None:
        raise ConflictError("An account with that email already exists.")
    user = User(email=email, password_hash=hash_password(password), is_verified=False)
    await user_crud.add(session, user)
    # MVP: verification email is logged, not sent. Verification NOT required to shorten.
    return user


async def authenticate(session: AsyncSession, email: str, password: str) -> User:
    user = await user_crud.get_by_email(session, email)
    if user is None or not verify_password(password, user.password_hash):
        raise AuthError("Invalid email or password.")  # generic — don't reveal which field
    return user


def issue_tokens(user_id: int, jti: str) -> tuple[str, str]:
    return create_access_token(user_id), create_refresh_token(user_id, jti)


async def revoke_refresh(redis: Redis, jti: str) -> None:
    ttl = get_settings().refresh_token_ttl_seconds
    await redis.set(f"{_REVOKED_PREFIX}{jti}", "1", ex=ttl)


async def is_refresh_revoked(redis: Redis, jti: str) -> bool:
    return await redis.exists(f"{_REVOKED_PREFIX}{jti}") == 1
