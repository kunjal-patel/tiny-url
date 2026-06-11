from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "dev"                       # dev | staging | production
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5433/urlshortener"
    redis_url: str = "redis://localhost:6380/0"

    base_url: str = "http://localhost:8085"        # used to build short URLs + anti-loop check
    own_domains: list[str] = ["localhost", "localhost:8085"]
    trust_forwarded_for: bool = False              # only trust XFF behind a known proxy
    trusted_proxy_count: int = 0                   # # of trusted proxies in front of the app

    jwt_secret: str = "dev-secret-change-me"
    jwt_algorithm: str = "HS256"
    access_token_ttl_seconds: int = 900            # 15 min
    refresh_token_ttl_seconds: int = 1209600       # 14 days

    code_length: int = 7
    max_url_length: int = 2048
    code_collision_retries: int = 5
    dedup_authenticated: bool = True               # re-shorten returns existing code

    # rate limits: "<limit>/<window_seconds>"
    rate_limit_shorten_anon: str = "10/60"
    rate_limit_shorten_auth: str = "60/60"
    rate_limit_login: str = "5/60"

    cache_ttl_seconds: int = 3600
    deny_list: list[str] = ["malware.test", "phishing.test", "evil.example"]
    screening_fail_open: bool = True               # on screener outage, allow creation

    redirect_status_code: int = 302
    deactivated_retention_days: int = 90


def validate_security_config(settings: "Settings") -> None:
    """Refuse to start with insecure defaults outside development.

    Raised problems are fatal in non-dev environments so a misconfigured
    deploy fails fast instead of running with a known-weak secret.
    """
    if settings.environment == "dev":
        return
    problems: list[str] = []
    if settings.jwt_secret == "dev-secret-change-me":
        problems.append("jwt_secret is still the insecure default")
    if settings.screening_fail_open:
        problems.append("screening_fail_open must be False outside dev")
    if problems:
        raise RuntimeError("Insecure configuration: " + "; ".join(problems))


@lru_cache
def get_settings() -> Settings:
    return Settings()
