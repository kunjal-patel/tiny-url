import pytest
from app.core.config import get_settings


@pytest.mark.asyncio
async def test_anon_shorten_is_rate_limited(client):
    # Default anon limit is 10/60 (rate_limit_shorten_anon). The 11th must 429.
    limit, _ = get_settings().rate_limit_shorten_anon.split("/")
    limit = int(limit)
    last = None
    for i in range(limit + 1):
        last = await client.post("/api/shorten", json={"url": f"https://example.com/{i}"})
    assert last.status_code == 429
    assert last.json()["error"] == "rate_limited"
    assert "retry-after" in {k.lower() for k in last.headers}


@pytest.mark.asyncio
async def test_xff_spoofing_does_not_bypass_rate_limit(client):
    # F2: rotating X-Forwarded-For per request must NOT reset the anon limiter
    # (it would if the limiter keyed on the spoofable header).
    limit, _ = get_settings().rate_limit_shorten_anon.split("/")
    limit = int(limit)
    last = None
    for i in range(limit + 1):
        last = await client.post(
            "/api/shorten",
            json={"url": f"https://example.com/{i}"},
            headers={"X-Forwarded-For": f"10.0.0.{i}"},
        )
    assert last.status_code == 429, (
        "rotating X-Forwarded-For bypassed the rate limiter (F2)"
    )
