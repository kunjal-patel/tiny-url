from datetime import datetime, timedelta, timezone
from jose import jwt
from passlib.context import CryptContext
from app.core.config import get_settings

_pwd = CryptContext(schemes=["argon2", "bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return _pwd.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return _pwd.verify(password, password_hash)


def _encode(sub: str, ttl_seconds: int, token_type: str, jti: str | None = None) -> str:
    s = get_settings()
    now = datetime.now(timezone.utc)
    claims = {
        "sub": sub,
        "type": token_type,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=ttl_seconds)).timestamp()),
    }
    if jti is not None:
        claims["jti"] = jti
    return jwt.encode(claims, s.jwt_secret, algorithm=s.jwt_algorithm)


def create_access_token(user_id: int) -> str:
    s = get_settings()
    return _encode(str(user_id), s.access_token_ttl_seconds, "access")


def create_refresh_token(user_id: int, jti: str) -> str:
    s = get_settings()
    return _encode(str(user_id), s.refresh_token_ttl_seconds, "refresh", jti=jti)


def _decode(token: str, expected_type: str) -> dict:
    s = get_settings()
    payload = jwt.decode(
        token,
        s.jwt_secret,
        algorithms=[s.jwt_algorithm],
        options={"require": ["exp", "iat", "sub", "type"]},
    )
    if payload.get("type") != expected_type:
        raise ValueError("wrong token type")
    return payload


def decode_access_token(token: str) -> dict:
    return _decode(token, "access")


def decode_refresh_token(token: str) -> dict:
    return _decode(token, "refresh")
