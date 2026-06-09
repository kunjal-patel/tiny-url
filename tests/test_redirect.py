import pytest


@pytest.mark.asyncio
async def test_shorten_then_redirect_roundtrip(client):
    r = await client.post("/api/shorten", json={"url": "example.com/landing"})
    assert r.status_code == 201
    code = r.json()["code"]

    r2 = await client.get(f"/{code}", follow_redirects=False)
    assert r2.status_code == 302
    assert r2.headers["location"] == "https://example.com/landing"


@pytest.mark.asyncio
async def test_unknown_code_returns_404(client):
    r = await client.get("/doesnotexist", follow_redirects=False)
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_anon_rate_limit_returns_429_with_retry_after(client):
    # default anon limit is 10/60; 11th call should 429
    last = None
    for _ in range(11):
        last = await client.post("/api/shorten", json={"url": "https://example.com/x"})
    assert last.status_code == 429
    assert "retry-after" in {k.lower() for k in last.headers.keys()}


@pytest.mark.asyncio
async def test_malicious_url_rejected_422(client):
    r = await client.post("/api/shorten", json={"url": "https://malware.test/x"})
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_missing_url_400(client):
    r = await client.post("/api/shorten", json={"url": ""})
    assert r.status_code == 400
