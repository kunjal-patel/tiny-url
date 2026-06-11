import pytest

_PW = "Sup3rStr0ng!"


async def _register_and_login(client, email, password=_PW):
    r = await client.post("/api/auth/register", json={"email": email, "password": password})
    assert r.status_code == 201, r.text
    r = await client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


async def _create_link(client, token, url="https://example.com/owned"):
    r = await client.post("/api/shorten", json={"url": url},
                          headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


@pytest.mark.asyncio
async def test_owner_can_deactivate_own_link(client):
    token = await _register_and_login(client, "owner@example.com")
    link_id = await _create_link(client, token)
    r = await client.post(f"/api/links/{link_id}/deactivate",
                          headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200


@pytest.mark.asyncio
async def test_other_user_cannot_deactivate_link(client):
    owner = await _register_and_login(client, "owner2@example.com")
    link_id = await _create_link(client, owner)
    attacker = await _register_and_login(client, "attacker@example.com")
    r = await client.post(f"/api/links/{link_id}/deactivate",
                          headers={"Authorization": f"Bearer {attacker}"})
    assert r.status_code == 403
    assert r.json()["error"] == "forbidden"


@pytest.mark.asyncio
async def test_other_user_cannot_delete_link(client):
    owner = await _register_and_login(client, "owner3@example.com")
    link_id = await _create_link(client, owner)
    attacker = await _register_and_login(client, "attacker3@example.com")
    r = await client.delete(f"/api/links/{link_id}",
                            headers={"Authorization": f"Bearer {attacker}"})
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_other_user_cannot_reactivate_link(client):
    owner = await _register_and_login(client, "owner4@example.com")
    link_id = await _create_link(client, owner)
    await client.post(f"/api/links/{link_id}/deactivate",
                      headers={"Authorization": f"Bearer {owner}"})
    attacker = await _register_and_login(client, "attacker4@example.com")
    r = await client.post(f"/api/links/{link_id}/reactivate",
                          headers={"Authorization": f"Bearer {attacker}"})
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_list_only_returns_own_links(client):
    a = await _register_and_login(client, "lister-a@example.com")
    await _create_link(client, a, url="https://example.com/a-only")
    b = await _register_and_login(client, "lister-b@example.com")
    r = await client.get("/api/links", headers={"Authorization": f"Bearer {b}"})
    assert r.status_code == 200
    assert r.json()["total"] == 0  # B sees none of A's links


@pytest.mark.asyncio
async def test_unknown_link_id_is_404(client):
    token = await _register_and_login(client, "nf@example.com")
    r = await client.post("/api/links/999999/deactivate",
                          headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 404
