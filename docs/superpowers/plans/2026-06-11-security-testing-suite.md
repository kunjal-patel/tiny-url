# Security Regression Test Suite + Audit Report Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a deterministic, CI-runnable pytest suite that exercises the URL shortener's authn/authz, JWT handling, rate limiting, redirect, and input-validation surfaces against known attack classes, and produce an audit report documenting findings F1–F6.

**Architecture:** Tests live in the existing `tests/` directory and reuse the established fixtures from `tests/conftest.py` (function-scoped async engine, ASGI `client`, `fake_redis`). Tests that expose a real bug (F1, F2) are written red-first; the minimal hardening fix is applied in app code in the same task, then the test goes green. The hardening fixes that need their own design (broader F2 trust config, F3 startup guard) are deferred to **Plan B** (`2026-06-11-security-remediations.md`). F4 (private-IP destinations) is a **documented accepted risk** per user decision — its test asserts such URLs are *allowed*.

**Tech Stack:** Python 3.12, pytest + pytest-asyncio (`asyncio_mode = "auto"`), httpx ASGI client, fakeredis, python-jose (JWT), SQLAlchemy async.

---

## Environment Notes

- Run tests from repo root: `pytest -q`. A single test: `pytest tests/test_security_<x>.py::test_name -v`.
- Postgres must be reachable. Local default DSN is `postgresql+asyncpg://postgres:postgres@localhost:5433/urlshortener_test` (docker-compose remap); CI sets `TEST_DATABASE_URL` to `:5432`. Bring up local infra with `docker compose up -d db redis` if needed.
- The `client` fixture overrides `get_postgres_db` and `get_redis` with the test engine and fakeredis. Use it for all HTTP-level tests.
- JWT helpers: `app.core.security.create_access_token(user_id: int)`, `decode_access_token`, `_encode`. Settings: `app.core.config.get_settings()` → `jwt_secret`, `jwt_algorithm` (`HS256`), `access_token_ttl_seconds`.
- Error envelope is `{"error": <code>, "message": <msg>}` (see `app/core/exceptions.py`). Auth failures use code `unauthorized` (401); ownership failures use `forbidden` (403).
- `client_ip` reads `X-Forwarded-For` first (`app/core/dependencies.py:16-20`). The anon shorten limiter keys on `shorten:ip:<client_ip>` (`app/api/v1/endpoints/shorten.py:28`).

## Helper: registering + authenticating a user in tests

Several tasks need an authenticated client. Repeat this exact helper inside each test file that needs it (tests may be read/run out of order — do not rely on a shared import unless a task explicitly creates one):

```python
async def _register_and_login(client, email="user@example.test", password="hunter2pw"):
    r = await client.post("/api/auth/register", json={"email": email, "password": password})
    assert r.status_code == 201, r.text
    r = await client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]
```

---

### Task 1: Audit report skeleton

**Files:**
- Create: `docs/superpowers/security/2026-06-11-audit-report.md`

- [ ] **Step 1: Write the audit report with all findings and OPEN status**

Create `docs/superpowers/security/2026-06-11-audit-report.md` with this exact content:

```markdown
# Security Audit Report — URL Shortener

**Date:** 2026-06-11
**Scope:** Local application (FastAPI backend) owned by the tester. Authorized self-assessment. No live AWS infra in scope.
**Method:** Source review + deterministic functional security tests (pytest).

## Findings

| ID | Title | Severity | Status | Evidence / Test | Remediation |
|----|-------|----------|--------|-----------------|-------------|
| F1 | `optional_user` / JWT decode lacks claim hardening — malformed `sub` or missing claims raise a 500 instead of 401 | Medium | OPEN | `tests/test_security_jwt.py` | Plan B Task 1 |
| F2 | `X-Forwarded-For` trusted unconditionally → rate-limit bypass via header spoofing | High | OPEN | `tests/test_security_ratelimit.py` | Plan B Task 2 |
| F3 | Default `jwt_secret` and `screening_fail_open=True` ship as defaults with no startup guard | High | OPEN | n/a (config review) | Plan B Task 3 |
| F4 | Destinations to private/loopback/metadata IPs are shortenable | Medium | ACCEPTED RISK | `tests/test_security_redirect.py` | Accepted per product decision 2026-06-11; shortener intentionally allows any http(s) host |
| F5 | Redirect cache could serve a deleted link | Low | VERIFIED OK | `tests/test_security_redirect.py` | Deletion invalidates cache; regression-locked by test |
| F6 | CI has no SAST / dependency / secret scanning gates | Medium | OPEN | n/a | Plan C |

## Notes

Each finding's status is updated to CLOSED/VERIFIED as its test lands and (where applicable) its remediation merges. F4 is retained as an accepted risk with an explicit test asserting the allowed behavior, so any future change to that behavior is caught.
```

- [ ] **Step 2: Commit**

```bash
git add docs/superpowers/security/2026-06-11-audit-report.md
git commit -m "docs: security audit report skeleton (F1-F6)"
```

---

### Task 2: JWT tampering & claim-hardening tests (F1)

**Files:**
- Create: `tests/test_security_jwt.py`
- Modify (fix in this task): `app/core/dependencies.py`, `app/core/security.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_security_jwt.py`:

```python
import pytest
from datetime import datetime, timedelta, timezone
from jose import jwt
from app.core.config import get_settings


async def _register_and_login(client, email="jwt@example.test", password="hunter2pw"):
    r = await client.post("/api/auth/register", json={"email": email, "password": password})
    assert r.status_code == 201, r.text
    r = await client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def _make_token(claims: dict, *, secret: str | None = None, alg: str | None = None) -> str:
    s = get_settings()
    return jwt.encode(claims, secret or s.jwt_secret, algorithm=alg or s.jwt_algorithm)


@pytest.mark.asyncio
async def test_valid_token_reaches_protected_route(client):
    token = await _register_and_login(client)
    r = await client.get("/api/links", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200


@pytest.mark.asyncio
async def test_no_token_is_401(client):
    r = await client.get("/api/links")
    assert r.status_code == 401
    assert r.json()["error"] == "unauthorized"


@pytest.mark.asyncio
async def test_wrong_secret_is_401(client):
    token = _make_token(
        {"sub": "1", "type": "access",
         "iat": int(datetime.now(timezone.utc).timestamp()),
         "exp": int((datetime.now(timezone.utc) + timedelta(minutes=10)).timestamp())},
        secret="not-the-real-secret",
    )
    r = await client.get("/api/links", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_alg_none_is_rejected(client):
    # An attacker-forged unsigned token must never authenticate.
    token = jwt.encode({"sub": "1", "type": "access"}, "", algorithm="none")
    r = await client.get("/api/links", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_expired_token_is_401(client):
    token = _make_token(
        {"sub": "1", "type": "access",
         "iat": int((datetime.now(timezone.utc) - timedelta(hours=2)).timestamp()),
         "exp": int((datetime.now(timezone.utc) - timedelta(hours=1)).timestamp())},
    )
    r = await client.get("/api/links", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_refresh_token_rejected_on_access_route(client):
    # type="refresh" must not be accepted where an access token is expected.
    token = _make_token(
        {"sub": "1", "type": "refresh",
         "iat": int(datetime.now(timezone.utc).timestamp()),
         "exp": int((datetime.now(timezone.utc) + timedelta(minutes=10)).timestamp())},
    )
    r = await client.get("/api/links", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_non_integer_sub_is_401_not_500(client):
    # F1: a token with a non-integer sub must yield 401, not crash with 500.
    token = _make_token(
        {"sub": "not-an-int", "type": "access",
         "iat": int(datetime.now(timezone.utc).timestamp()),
         "exp": int((datetime.now(timezone.utc) + timedelta(minutes=10)).timestamp())},
    )
    r = await client.get("/api/links", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_missing_sub_is_401_not_500(client):
    # F1: a token with no sub claim must yield 401, not crash with 500.
    token = _make_token(
        {"type": "access",
         "iat": int(datetime.now(timezone.utc).timestamp()),
         "exp": int((datetime.now(timezone.utc) + timedelta(minutes=10)).timestamp())},
    )
    r = await client.get("/api/links", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401
```

- [ ] **Step 2: Run tests to verify the F1 cases fail**

Run: `pytest tests/test_security_jwt.py -v`
Expected: `test_non_integer_sub_is_401_not_500` and `test_missing_sub_is_401_not_500` FAIL with a 500 (ValueError from `int("not-an-int")` / KeyError on missing `sub`). The other tests should already PASS (python-jose rejects bad signature, alg=none, expired, and `_decode` rejects wrong `type`).

- [ ] **Step 3: Harden `decode_access_token` to require core claims**

In `app/core/security.py`, replace the `_decode` function (lines 41-46) with:

```python
def _decode(token: str, expected_type: str) -> dict:
    s = get_settings()
    payload = jwt.decode(
        token,
        s.jwt_secret,
        algorithms=[s.jwt_algorithm],
        options={"require": ["exp", "iat", "sub", "type"]},
    )
    if payload.get("type") != expected_type:
        raise ValueError("wrong token type")
    return payload
```

- [ ] **Step 4: Harden `optional_user` to fail closed on bad `sub`**

In `app/core/dependencies.py`, replace the body of `optional_user` (lines 29-35, from `token = ...` to the end) with:

```python
    token = authorization.split(" ", 1)[1]
    try:
        payload = decode_access_token(token)
        user_id = int(payload["sub"])
    except (ValueError, KeyError, Exception):
        return None
    user = await session.get(User, user_id)
    return user
```

Note: `except (ValueError, KeyError, Exception)` is redundant (Exception subsumes the others) but documents intent; if a linter objects, use `except Exception:` alone — the key change is that `int(payload["sub"])` is now *inside* the try so a bad/missing `sub` returns `None` (→ 401 via `current_user`) instead of raising a 500.

- [ ] **Step 5: Run tests to verify they pass**

Run: `pytest tests/test_security_jwt.py -v`
Expected: all 8 tests PASS.

- [ ] **Step 6: Run the full suite to check for regressions**

Run: `pytest -q`
Expected: all tests PASS (the hardening only changes error paths, not happy paths).

- [ ] **Step 7: Update audit report F1 status**

In `docs/superpowers/security/2026-06-11-audit-report.md`, change F1's Status from `OPEN` to `CLOSED` and its Remediation cell to `Hardened in app/core/security.py + dependencies.py; regression-locked by tests/test_security_jwt.py`.

- [ ] **Step 8: Commit**

```bash
git add tests/test_security_jwt.py app/core/security.py app/core/dependencies.py docs/superpowers/security/2026-06-11-audit-report.md
git commit -m "test: JWT tampering security tests + harden claim validation (F1)"
```

---

### Task 3: Authorization / IDOR regression tests on /api/links/{id}

**Files:**
- Create: `tests/test_security_authz.py`

This task locks the *existing* correct ownership enforcement (`_get_owned` in `app/services/link_service.py:97-103`). No app changes expected — these are regression locks.

- [ ] **Step 1: Write the tests**

Create `tests/test_security_authz.py`:

```python
import pytest


async def _register_and_login(client, email, password="hunter2pw"):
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
    token = await _register_and_login(client, "owner@example.test")
    link_id = await _create_link(client, token)
    r = await client.post(f"/api/links/{link_id}/deactivate",
                          headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200


@pytest.mark.asyncio
async def test_other_user_cannot_deactivate_link(client):
    owner = await _register_and_login(client, "owner2@example.test")
    link_id = await _create_link(client, owner)
    attacker = await _register_and_login(client, "attacker@example.test")
    r = await client.post(f"/api/links/{link_id}/deactivate",
                          headers={"Authorization": f"Bearer {attacker}"})
    assert r.status_code == 403
    assert r.json()["error"] == "forbidden"


@pytest.mark.asyncio
async def test_other_user_cannot_delete_link(client):
    owner = await _register_and_login(client, "owner3@example.test")
    link_id = await _create_link(client, owner)
    attacker = await _register_and_login(client, "attacker3@example.test")
    r = await client.delete(f"/api/links/{link_id}",
                            headers={"Authorization": f"Bearer {attacker}"})
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_other_user_cannot_reactivate_link(client):
    owner = await _register_and_login(client, "owner4@example.test")
    link_id = await _create_link(client, owner)
    await client.post(f"/api/links/{link_id}/deactivate",
                      headers={"Authorization": f"Bearer {owner}"})
    attacker = await _register_and_login(client, "attacker4@example.test")
    r = await client.post(f"/api/links/{link_id}/reactivate",
                          headers={"Authorization": f"Bearer {attacker}"})
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_list_only_returns_own_links(client):
    a = await _register_and_login(client, "lister-a@example.test")
    await _create_link(client, a, url="https://example.com/a-only")
    b = await _register_and_login(client, "lister-b@example.test")
    r = await client.get("/api/links", headers={"Authorization": f"Bearer {b}"})
    assert r.status_code == 200
    assert r.json()["total"] == 0  # B sees none of A's links


@pytest.mark.asyncio
async def test_unknown_link_id_is_404(client):
    token = await _register_and_login(client, "nf@example.test")
    r = await client.post("/api/links/999999/deactivate",
                          headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 404
```

- [ ] **Step 2: Run tests**

Run: `pytest tests/test_security_authz.py -v`
Expected: all 6 PASS (ownership is already enforced). If any FAIL, that is a real authz bug — stop and add it to the audit report as a new finding before continuing.

- [ ] **Step 3: Commit**

```bash
git add tests/test_security_authz.py
git commit -m "test: authorization/IDOR regression tests for /api/links"
```

---

### Task 4: Rate-limit enforcement + X-Forwarded-For spoof (F2)

**Files:**
- Create: `tests/test_security_ratelimit.py`
- Modify (fix in this task): `app/core/dependencies.py`, `app/core/config.py`

The fix is the *minimal* part of F2: make X-Forwarded-For trust opt-in via a setting defaulting to off. (Broader proxy-aware client-IP handling is Plan B Task 2, which builds on this setting.)

- [ ] **Step 1: Write the failing test**

Create `tests/test_security_ratelimit.py`:

```python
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
```

- [ ] **Step 2: Run tests to verify the spoof test fails**

Run: `pytest tests/test_security_ratelimit.py -v`
Expected: `test_anon_shorten_is_rate_limited` PASSES; `test_xff_spoofing_does_not_bypass_rate_limit` FAILS (each spoofed IP gets its own counter, so the 11th request still succeeds).

- [ ] **Step 3: Add the trust setting**

In `app/core/config.py`, add this line in the `Settings` class, right after the `own_domains` line (line 12):

```python
    trust_forwarded_for: bool = False              # only trust XFF behind a known proxy
```

- [ ] **Step 4: Make `client_ip` honor the setting**

In `app/core/dependencies.py`, replace `client_ip` (lines 16-20) with:

```python
def client_ip(request: Request) -> str:
    settings = get_settings()
    if settings.trust_forwarded_for:
        fwd = request.headers.get("x-forwarded-for")
        if fwd:
            return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"
```

Add the import at the top of the file (after the existing `from app.utils.ratelimit import RateLimiter` line):

```python
from app.core.config import get_settings
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `pytest tests/test_security_ratelimit.py -v`
Expected: both tests PASS. With `trust_forwarded_for=False` (default), all spoofed requests share `request.client.host`, so the limiter trips.

- [ ] **Step 6: Run full suite for regressions**

Run: `pytest -q`
Expected: all PASS.

- [ ] **Step 7: Update audit report F2 status**

In `docs/superpowers/security/2026-06-11-audit-report.md`, change F2's Status to `PARTIALLY CLOSED` and Remediation cell to `XFF trust now opt-in (trust_forwarded_for, default False) — see app/core/dependencies.py; proxy-aware handling completed in Plan B Task 2`.

- [ ] **Step 8: Commit**

```bash
git add tests/test_security_ratelimit.py app/core/config.py app/core/dependencies.py docs/superpowers/security/2026-06-11-audit-report.md
git commit -m "test: rate-limit + XFF-spoof tests; make XFF trust opt-in (F2)"
```

---

### Task 5: Redirect, open-redirect & cache-on-delete tests (F4 accepted, F5 verify)

**Files:**
- Create: `tests/test_security_redirect.py`

No app changes — F4 is accepted (private hosts allowed), F5 is verified OK (delete invalidates cache).

- [ ] **Step 1: Write the tests**

Create `tests/test_security_redirect.py`:

```python
import pytest


async def _register_and_login(client, email="redir@example.test", password="hunter2pw"):
    r = await client.post("/api/auth/register", json={"email": email, "password": password})
    assert r.status_code == 201, r.text
    r = await client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.mark.asyncio
async def test_only_http_https_schemes_allowed(client):
    # javascript:/data:/file: must be rejected at creation (urlnorm allow-list).
    for bad in ["javascript:alert(1)", "data:text/html,<script>", "file:///etc/passwd"]:
        r = await client.post("/api/shorten", json={"url": bad})
        assert r.status_code == 400, f"{bad} should be rejected, got {r.status_code}"
        assert r.json()["error"] == "invalid_url"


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
    token = await _register_and_login(client)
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
    token = await _register_and_login(client, "f5@example.test")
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
```

- [ ] **Step 2: Run tests**

Run: `pytest tests/test_security_redirect.py -v`
Expected: all 7 PASS. If `test_deleted_link_not_served_from_cache` FAILS, F5 is a real bug — stop, update the audit report (F5 → OPEN), and fix `delete_link` to invalidate cache (it already calls `cache.invalidate` at `link_service.py:143`, so this should pass).

- [ ] **Step 3: Commit**

```bash
git add tests/test_security_redirect.py
git commit -m "test: redirect, scheme allow-list, F4 accepted-risk + F5 cache-on-delete"
```

---

### Task 6: Auth-flow abuse tests (refresh revocation, login limit)

**Files:**
- Create: `tests/test_security_authflow.py`

Locks revocation + login-rate-limit behavior (no app changes expected).

- [ ] **Step 1: Write the tests**

Create `tests/test_security_authflow.py`:

```python
import pytest
from app.core.config import get_settings


async def _register(client, email, password="hunter2pw"):
    r = await client.post("/api/auth/register", json={"email": email, "password": password})
    assert r.status_code == 201, r.text


@pytest.mark.asyncio
async def test_revoked_refresh_token_cannot_mint_access(client):
    await _register(client, "rev@example.test")
    r = await client.post("/api/auth/login",
                          json={"email": "rev@example.test", "password": "hunter2pw"})
    refresh = r.json()["refresh_token"]
    # logout revokes the refresh token
    r = await client.post("/api/auth/logout", json={"refresh_token": refresh})
    assert r.status_code == 204
    # subsequent refresh must be rejected
    r = await client.post("/api/auth/refresh", json={"refresh_token": refresh})
    assert r.status_code == 401
    assert r.json()["error"] == "unauthorized"


@pytest.mark.asyncio
async def test_garbage_refresh_token_is_401_on_refresh(client):
    r = await client.post("/api/auth/refresh", json={"refresh_token": "not.a.jwt"})
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_logout_is_idempotent_for_garbage_token(client):
    r = await client.post("/api/auth/logout", json={"refresh_token": "not.a.jwt"})
    assert r.status_code == 204


@pytest.mark.asyncio
async def test_login_is_rate_limited(client):
    await _register(client, "loginrl@example.test")
    limit, _ = get_settings().rate_limit_login.split("/")
    limit = int(limit)
    last = None
    for _ in range(limit + 1):
        last = await client.post("/api/auth/login",
                                 json={"email": "loginrl@example.test", "password": "wrongpw"})
    assert last.status_code == 429
```

- [ ] **Step 2: Run tests**

Run: `pytest tests/test_security_authflow.py -v`
Expected: all 4 PASS. (Login with wrong password normally 401s; once over the limit it 429s before auth check — `limiter.check` runs first in `login_endpoint`.)

- [ ] **Step 3: Commit**

```bash
git add tests/test_security_authflow.py
git commit -m "test: auth-flow abuse tests (refresh revocation, login rate limit)"
```

---

### Task 7: Final suite run + audit report sync

**Files:**
- Modify: `docs/superpowers/security/2026-06-11-audit-report.md`

- [ ] **Step 1: Run the entire test suite**

Run: `pytest -q`
Expected: all tests PASS (pre-existing + the 5 new security test files).

- [ ] **Step 2: Reconcile the audit report**

Open `docs/superpowers/security/2026-06-11-audit-report.md` and confirm each finding's Status reflects reality after this plan:
- F1 → CLOSED (Task 2)
- F2 → PARTIALLY CLOSED (Task 4; full close in Plan B)
- F3 → OPEN (Plan B)
- F4 → ACCEPTED RISK (Task 5 test locks it)
- F5 → VERIFIED OK (Task 5 test locks it)
- F6 → OPEN (Plan C)

Fix any cell that is out of sync.

- [ ] **Step 3: Commit**

```bash
git add docs/superpowers/security/2026-06-11-audit-report.md
git commit -m "docs: sync security audit report after test suite"
```

---

## Self-Review

- **Spec coverage:** Test suite (Tasks 2–6) ✓, audit report (Tasks 1,7) ✓. Findings F1 (Task 2), F2 (Task 4), F4/F5 (Task 5) covered; F3 and F6 are explicitly deferred to Plans B and C. CI scanners are Plan C.
- **Placeholders:** none — every test and fix shows full code.
- **Type/name consistency:** `_decode`/`decode_access_token` signatures unchanged; `client_ip` signature unchanged; `trust_forwarded_for` defined in Task 4 Step 3 before use in Step 4; error codes (`unauthorized`/`forbidden`/`invalid_url`/`rate_limited`) match `app/core/exceptions.py`.
