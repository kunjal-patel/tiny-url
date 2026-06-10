from urllib.parse import urlparse
from app.core.config import get_settings
from app.core.exceptions import ValidationError

_ALLOWED_SCHEMES = {"http", "https"}


def normalize_url(raw: str) -> str:
    settings = get_settings()
    if not raw or not raw.strip():
        raise ValidationError("URL is required.")
    candidate = raw.strip()

    if any(ord(c) < 32 or ord(c) == 127 for c in candidate):
        raise ValidationError("URL contains control characters.")

    if "://" not in candidate:
        candidate = "https://" + candidate

    if len(candidate) > settings.max_url_length:
        raise ValidationError(f"URL exceeds {settings.max_url_length} characters.")

    parsed = urlparse(candidate)
    if parsed.scheme not in _ALLOWED_SCHEMES:
        raise ValidationError("Only http and https URLs are allowed.")
    if not parsed.netloc:
        raise ValidationError("URL must include a host.")

    host = parsed.netloc.lower()
    if host in {d.lower() for d in settings.own_domains}:
        raise ValidationError("Cannot shorten a link to this service.")

    return candidate
