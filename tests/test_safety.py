import pytest
from app.utils.safety import DenyListScreener, get_screener


@pytest.mark.asyncio
async def test_clean_url_is_allowed():
    screener = DenyListScreener(deny=["malware.test"], allow=[])
    assert await screener.is_safe("https://example.com/page") is True


@pytest.mark.asyncio
async def test_denied_host_is_blocked():
    screener = DenyListScreener(deny=["malware.test"], allow=[])
    assert await screener.is_safe("https://malware.test/payload") is False


@pytest.mark.asyncio
async def test_allow_list_overrides_deny():
    screener = DenyListScreener(deny=["example.com"], allow=["example.com"])
    assert await screener.is_safe("https://example.com") is True


@pytest.mark.asyncio
async def test_subdomain_of_denied_host_is_blocked():
    screener = DenyListScreener(deny=["malware.test"], allow=[])
    assert await screener.is_safe("https://cdn.malware.test/x") is False


def test_get_screener_returns_a_screener():
    assert hasattr(get_screener(), "is_safe")
