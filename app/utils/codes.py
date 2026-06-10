import secrets
from app.core.config import get_settings

_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"  # Base62

RESERVED_WORDS = {
    "api", "admin", "login", "signup", "register", "logout", "dashboard",
    "links", "shorten", "redirect", "static", "health", "favicon.ico",
    "robots.txt", "auth", "me", "settings",
}


def generate_code() -> str:
    """Random URL-safe Base62 code; regenerate if it lands on a reserved word."""
    length = get_settings().code_length
    while True:
        code = "".join(secrets.choice(_ALPHABET) for _ in range(length))
        if not is_reserved(code):
            return code


def is_reserved(value: str) -> bool:
    return value.lower() in RESERVED_WORDS
