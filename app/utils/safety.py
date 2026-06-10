from typing import Protocol
from urllib.parse import urlparse
from app.core.config import get_settings


class SafetyScreener(Protocol):
    async def is_safe(self, url: str) -> bool:
        """Return True if the URL is safe to shorten."""
        ...


class DenyListScreener:
    """MVP screener: internal allow/deny lists by host (suffix match).

    Real reputation providers (e.g. Google Safe Browsing) can implement the
    same Protocol later. The allow list takes precedence over the deny list.
    """

    def __init__(self, deny: list[str], allow: list[str]):
        self._deny = [d.lower() for d in deny]
        self._allow = [a.lower() for a in allow]

    async def is_safe(self, url: str) -> bool:
        host = (urlparse(url).hostname or "").lower()
        if not host:
            return False
        if self._host_matches(host, self._allow):
            return True
        if self._host_matches(host, self._deny):
            return False
        return True

    @staticmethod
    def _host_matches(host: str, patterns: list[str]) -> bool:
        return any(host == p or host.endswith("." + p) for p in patterns)


def get_screener() -> SafetyScreener:
    settings = get_settings()
    return DenyListScreener(deny=settings.deny_list, allow=[])
