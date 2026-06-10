import pytest


async def _register_and_login(client, email="owner@example.com"):
    await client.post("/api/auth/register", json={"email": email, "password": "Sup3rStr0ng!"})
    r = await client.post("/api/auth/login", json={"email": email, "password": "Sup3rStr0ng!"})
    return r.json()["access_token"]


@pytest.mark.asyncio
async def test_authenticated_shorten_is_owned(client):
    token = await _register_and_login(client)
    r = await client.post("/api/shorten", json={"url": "https://owned.example/x"},
                          headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 201
    # list endpoint (Task 16) shows it; here we assert via re-shorten dedup
    r2 = await client.post("/api/shorten", json={"url": "https://owned.example/x"},
                           headers={"Authorization": f"Bearer {token}"})
    assert r2.json()["code"] == r.json()["code"]  # dedup returns same code


@pytest.mark.asyncio
async def test_new_code_flag_forces_distinct_code(client):
    token = await _register_and_login(client, "owner2@example.com")
    a = await client.post("/api/shorten", json={"url": "https://owned.example/y"},
                          headers={"Authorization": f"Bearer {token}"})
    b = await client.post("/api/shorten", json={"url": "https://owned.example/y", "new_code": True},
                          headers={"Authorization": f"Bearer {token}"})
    assert a.json()["code"] != b.json()["code"]


@pytest.mark.asyncio
async def test_anonymous_link_has_no_owner(client):
    # anonymous re-shorten yields distinct codes (no dedup)
    a = await client.post("/api/shorten", json={"url": "https://anon.example/z"})
    b = await client.post("/api/shorten", json={"url": "https://anon.example/z"})
    assert a.json()["code"] != b.json()["code"]


@pytest.mark.asyncio
async def test_owner_can_deactivate_and_it_stops_resolving(client, fake_redis):
    token = await _register_and_login(client, "deact@example.com")
    h = {"Authorization": f"Bearer {token}"}
    created = await client.post("/api/shorten", json={"url": "https://stop.example"}, headers=h)
    link_id = created.json()["id"]
    code = created.json()["code"]
    await client.get(f"/{code}", follow_redirects=False)  # populate cache

    r = await client.post(f"/api/links/{link_id}/deactivate", headers=h)
    assert r.status_code == 200
    # cache cleared
    assert await fake_redis.get(f"redirect:{code}") is None
    # now 410
    gone = await client.get(f"/{code}", follow_redirects=False)
    assert gone.status_code == 410


@pytest.mark.asyncio
async def test_non_owner_cannot_deactivate_403(client):
    owner = await _register_and_login(client, "real@example.com")
    other = await _register_and_login(client, "intruder@example.com")
    created = await client.post("/api/shorten", json={"url": "https://guard.example"},
                                headers={"Authorization": f"Bearer {owner}"})
    link_id = created.json()["id"]
    r = await client.post(f"/api/links/{link_id}/deactivate",
                          headers={"Authorization": f"Bearer {other}"})
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_delete_link_returns_404_on_redirect(client):
    token = await _register_and_login(client, "del@example.com")
    h = {"Authorization": f"Bearer {token}"}
    created = await client.post("/api/shorten", json={"url": "https://del.example"}, headers=h)
    link_id = created.json()["id"]
    code = created.json()["code"]
    r = await client.delete(f"/api/links/{link_id}", headers=h)
    assert r.status_code == 204
    gone = await client.get(f"/{code}", follow_redirects=False)
    assert gone.status_code in (404, 410)


@pytest.mark.asyncio
async def test_deactivate_missing_link_404(client):
    token = await _register_and_login(client, "missing@example.com")
    r = await client.post("/api/links/999999/deactivate",
                          headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_owner_can_reactivate_and_it_resolves_again(client, fake_redis):
    token = await _register_and_login(client, "react@example.com")
    h = {"Authorization": f"Bearer {token}"}
    created = await client.post("/api/shorten", json={"url": "https://back.example"}, headers=h)
    link_id = created.json()["id"]
    code = created.json()["code"]

    await client.post(f"/api/links/{link_id}/deactivate", headers=h)
    assert (await client.get(f"/{code}", follow_redirects=False)).status_code == 410

    r = await client.post(f"/api/links/{link_id}/reactivate", headers=h)
    assert r.status_code == 200
    assert r.json()["status"] == "active"
    # resolves again
    ok = await client.get(f"/{code}", follow_redirects=False)
    assert ok.status_code == 302


@pytest.mark.asyncio
async def test_non_owner_cannot_reactivate_403(client):
    owner = await _register_and_login(client, "rowner@example.com")
    other = await _register_and_login(client, "rintruder@example.com")
    created = await client.post("/api/shorten", json={"url": "https://rguard.example"},
                                headers={"Authorization": f"Bearer {owner}"})
    link_id = created.json()["id"]
    await client.post(f"/api/links/{link_id}/deactivate",
                      headers={"Authorization": f"Bearer {owner}"})
    r = await client.post(f"/api/links/{link_id}/reactivate",
                          headers={"Authorization": f"Bearer {other}"})
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_reactivate_keeps_code_unique(client):
    """Reactivating must not duplicate the code; it reuses the same row/code."""
    token = await _register_and_login(client, "uniq@example.com")
    h = {"Authorization": f"Bearer {token}"}
    created = await client.post("/api/shorten", json={"url": "https://uniq.example"}, headers=h)
    link_id = created.json()["id"]
    code = created.json()["code"]
    await client.post(f"/api/links/{link_id}/deactivate", headers=h)
    r = await client.post(f"/api/links/{link_id}/reactivate", headers=h)
    assert r.json()["code"] == code  # same code, no new link created


@pytest.mark.asyncio
async def test_reactivate_missing_link_404(client):
    token = await _register_and_login(client, "rmissing@example.com")
    r = await client.post("/api/links/999999/reactivate",
                          headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 404
