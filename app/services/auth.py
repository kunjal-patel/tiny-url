from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import User
from app.security import hash_password, verify_password
from app.errors import ConflictError, ValidationError, AuthError

# Tiny built-in breached/common list for the MVP. A real deploy swaps in a
# proper check (e.g. HaveIBeenPwned k-anonymity range API).
_COMMON_PASSWORDS = {"password", "12345678", "qwertyui", "password1", "11111111", "letmein1"}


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
    existing = await session.scalar(select(User).where(User.email == email))
    if existing is not None:
        raise ConflictError("An account with that email already exists.")
    user = User(email=email, password_hash=hash_password(password), is_verified=False)
    session.add(user)
    await session.commit()
    await session.refresh(user)
    # MVP: verification email is logged, not sent. Verification NOT required to shorten.
    return user


async def authenticate(session: AsyncSession, email: str, password: str) -> User:
    user = await session.scalar(select(User).where(User.email == email))
    if user is None or not verify_password(password, user.password_hash):
        raise AuthError("Invalid email or password.")  # generic — don't reveal which field
    return user
