import pytest

_PW = "Sup3rStr0ng!"


async def _register_and_login(client, email="redir@example.com", password=_PW):
    r = await client.post("/api/auth/register", json={"email": email, "password": password})
    assert r.status_code == 201, r.text
    r = await client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.mark.asyncio
async def test_explicit_non_http_scheme_is_rejected(client):
    # A URL that explicitly carries a non-http(s) scheme (contains "://") must be
    # rejected by the urlnorm allow-list.
    for bad in ["file:///etc/passwd", "ftp://host/x", "gopher://host/"]:
        r = await client.post("/api/shorten", json={"url": bad})
        assert r.status_code == 400, f"{bad} should be rejected, got {r.status_code}"
        assert r.json()["error"] == "invalid_url"


@pytest.mark.asyncio
async def test_schemeless_dangerous_token_is_coerced_to_https(client):
    # F7 (Low, noted): urlnorm prepends "https://" to any input lacking "://",
    # so "javascript:alert(1)" becomes the https URL "https://javascript:alert(1)".
    # The stored destination is therefore an https URL (scheme=https), NOT an
    # executable javascript: URL, so it is not an XSS/open-redirect-to-script
    # vector. It IS a malformed destination (its "host" is "javascript:alert(1)"),
    # which is the substance of F7. We assert at the storage boundary — the
    # meaningful lock — rather than driving an HTTP client through the
    # deliberately malformed redirect Location header.
    from urllib.parse import urlparse

    r = await client.post("/api/shorten", json={"url": "javascript:alert(1)"})
    assert r.status_code == 201
    dest = r.json()["destination"]
    assert dest == "https://javascript:alert(1)"
    assert urlparse(dest).scheme == "https"  # not an executable javascript: scheme


@pytest.mark.asyncio
async def test_private_ip_destination_is_allowed_accepted_risk(client):
    # F4 ACCEPTED RISK: the shortener intentionally allows any http(s) host,
    # including private/loopback/metadata addresses. This test locks that
    # decision — if it ever starts failing, F4 behavior changed on purpose.
    for host in ["http://127.0.0.1/x", "http://169.254.169.254/latest/meta-data",
                 "http://10.0.0.5/internal"]:
        r = await client.post("/api/shorten", json={"url": host})
        assert r.status_code == 201, f"{host} should be allowed (F4 accepted), got {r.status_code}"


@pytest.mark.asyncio
async def test_cannot_shorten_own_domain(client):
    # Anti-loop guard in urlnorm: own_domains includes localhost.
    r = await client.post("/api/shorten", json={"url": "http://localhost:8085/abc"})
    assert r.status_code == 400


@pytest.mark.asyncio
async def test_redirect_resolves_active_link(client):
    r = await client.post("/api/shorten", json={"url": "https://example.com/dest"})
    code = r.json()["code"]
    r = await client.get(f"/{code}", follow_redirects=False)
    assert r.status_code in (301, 302)
    assert r.headers["location"] == "https://example.com/dest"


@pytest.mark.asyncio
async def test_deactivated_link_returns_410(client):
    token = await _register_and_login(client, "gone@example.com")
    r = await client.post("/api/shorten", json={"url": "https://example.com/gone"},
                          headers={"Authorization": f"Bearer {token}"})
    code, link_id = r.json()["code"], r.json()["id"]
    await client.get(f"/{code}", follow_redirects=False)  # warm cache
    await client.post(f"/api/links/{link_id}/deactivate",
                      headers={"Authorization": f"Bearer {token}"})
    r = await client.get(f"/{code}", follow_redirects=False)
    assert r.status_code == 410


@pytest.mark.asyncio
async def test_deleted_link_not_served_from_cache(client):
    # F5: deletion must invalidate the redirect cache so a warmed code stops resolving.
    token = await _register_and_login(client, "f5@example.com")
    r = await client.post("/api/shorten", json={"url": "https://example.com/cached"},
                          headers={"Authorization": f"Bearer {token}"})
    code, link_id = r.json()["code"], r.json()["id"]
    r = await client.get(f"/{code}", follow_redirects=False)  # warm cache
    assert r.status_code in (301, 302)
    await client.delete(f"/api/links/{link_id}",
                        headers={"Authorization": f"Bearer {token}"})
    r = await client.get(f"/{code}", follow_redirects=False)
    assert r.status_code in (404, 410), "deleted link still resolved from cache (F5)"


@pytest.mark.asyncio
async def test_unknown_code_is_404(client):
    r = await client.get("/this-code-does-not-exist", follow_redirects=False)
    assert r.status_code == 404
