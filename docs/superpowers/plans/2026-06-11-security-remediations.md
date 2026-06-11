# Security Remediations Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close the security findings that need their own design (beyond the single-line fixes folded into the test-suite plan): complete proxy-aware client-IP handling (F2) and add a startup configuration guard that refuses insecure defaults in non-development environments (F3).

**Architecture:** Builds directly on `2026-06-11-security-testing-suite.md` — that plan must be executed first (it introduces `trust_forwarded_for` in `app/core/config.py` and the opt-in `client_ip`). This plan adds (1) a `trusted_proxy_count` setting so XFF is parsed correctly behind N known proxies, and (2) an `environment` setting plus a `validate_security_config()` called from the FastAPI lifespan that raises on insecure defaults when `environment != "dev"`.

**Tech Stack:** Python 3.12, FastAPI lifespan, Pydantic settings, pytest.

---

## Environment Notes

- Run tests from repo root: `pytest -q`.
- Settings live in `app/core/config.py` (`Settings` + `@lru_cache get_settings()`). Because `get_settings` is cached, tests that change settings must clear the cache: `get_settings.cache_clear()` and set env vars via `monkeypatch.setenv(...)` *before* calling it.
- App entry / lifespan is `app/main.py`.
- **Prerequisite:** `2026-06-11-security-testing-suite.md` Task 4 has landed, so `trust_forwarded_for: bool = False` exists in `Settings` and `client_ip` already gates on it.

---

### Task 1: Environment setting + security-config startup guard (F3)

**Files:**
- Modify: `app/core/config.py`
- Modify: `app/main.py`
- Create: `tests/test_security_config.py`

- [ ] **Step 1: Write the failing test**

Create `tests/test_security_config.py`:

```python
import pytest
from app.core.config import Settings, get_settings, validate_security_config


def test_dev_environment_allows_default_secret():
    s = Settings(environment="dev", jwt_secret="dev-secret-change-me")
    validate_security_config(s)  # no raise in dev


def test_prod_rejects_default_jwt_secret():
    s = Settings(environment="production", jwt_secret="dev-secret-change-me")
    with pytest.raises(RuntimeError, match="jwt_secret"):
        validate_security_config(s)


def test_prod_rejects_fail_open_screening():
    s = Settings(environment="production", jwt_secret="a-real-strong-secret-value",
                 screening_fail_open=True)
    with pytest.raises(RuntimeError, match="screening_fail_open"):
        validate_security_config(s)


def test_prod_accepts_hardened_config():
    s = Settings(environment="production", jwt_secret="a-real-strong-secret-value",
                 screening_fail_open=False)
    validate_security_config(s)  # no raise
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_security_config.py -v`
Expected: FAIL — `ImportError: cannot import name 'validate_security_config'` and `Settings` has no `environment` field.

- [ ] **Step 3: Add `environment` setting and the validator**

In `app/core/config.py`, add the `environment` field inside the `Settings` class, right after the `model_config` line (line 6):

```python
    environment: str = "dev"                       # dev | staging | production
```

Then add this module-level function after the `Settings` class and before `get_settings` (i.e. before line `@lru_cache`):

```python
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
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_security_config.py -v`
Expected: all 4 PASS.

- [ ] **Step 5: Call the guard from the existing app lifespan**

`app/main.py` already defines a `lifespan` (it starts the click-flush loop). Add the guard at the very start of that lifespan, before the existing body, so a misconfigured deploy fails fast on startup.

Add this import to the top of `app/main.py` (alongside the other `app.core` imports):

```python
from app.core.config import get_settings, validate_security_config
```

Then edit the `lifespan` function so its body begins with the guard call. The function currently is:

```python
@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(_click_flush_loop())
    try:
        yield
    finally:
        task.cancel()
```

Change it to:

```python
@asynccontextmanager
async def lifespan(app: FastAPI):
    validate_security_config(get_settings())
    task = asyncio.create_task(_click_flush_loop())
    try:
        yield
    finally:
        task.cancel()
```

- [ ] **Step 6: Verify the app still imports and starts in dev**

Run: `python -c "from app.main import app; print('ok')"`
Expected: prints `ok` (default `environment="dev"` skips the guard).

- [ ] **Step 7: Run full suite for regressions**

Run: `pytest -q`
Expected: all PASS. (Tests run with default `environment="dev"`, so the guard is a no-op for them.)

- [ ] **Step 8: Update audit report F3 status**

In `docs/superpowers/security/2026-06-11-audit-report.md`, change F3's Status to `CLOSED` and Remediation cell to `validate_security_config() in app/core/config.py, called from app/main.py lifespan; rejects default secret / fail-open outside dev. Tests: tests/test_security_config.py`.

- [ ] **Step 9: Commit**

```bash
git add app/core/config.py app/main.py tests/test_security_config.py docs/superpowers/security/2026-06-11-audit-report.md
git commit -m "feat: startup security-config guard rejecting insecure defaults (F3)"
```

---

### Task 2: Proxy-aware client IP — complete F2

**Files:**
- Modify: `app/core/config.py`
- Modify: `app/core/dependencies.py`
- Create: `tests/test_security_clientip.py`

Completes F2: when behind a known number of trusted proxies, take the Nth-from-rightmost XFF entry (the address the trusted proxy saw), not the leftmost (client-controlled) one. Default `trusted_proxy_count=0` keeps current safe behavior.

- [ ] **Step 1: Write the failing test**

Create `tests/test_security_clientip.py`:

```python
import pytest
from app.core.config import get_settings
from app.core.dependencies import _resolve_client_ip


def test_no_trust_ignores_xff():
    ip = _resolve_client_ip(
        xff="1.2.3.4, 5.6.7.8", peer="9.9.9.9",
        trust=False, proxy_count=0,
    )
    assert ip == "9.9.9.9"


def test_trust_one_proxy_takes_rightmost_before_proxy():
    # Client sent "1.2.3.4"; one trusted proxy appended the real peer.
    # XFF = "<client>, <real-client-as-seen-by-proxy>" -> with 1 proxy, take index -1.
    ip = _resolve_client_ip(
        xff="1.2.3.4, 203.0.113.7", peer="10.0.0.1",
        trust=True, proxy_count=1,
    )
    assert ip == "203.0.113.7"


def test_spoofed_extra_xff_entries_are_ignored_with_one_proxy():
    # Attacker prepends fake entries; with proxy_count=1 we still take index -1.
    ip = _resolve_client_ip(
        xff="evil, evil2, 203.0.113.7", peer="10.0.0.1",
        trust=True, proxy_count=1,
    )
    assert ip == "203.0.113.7"


def test_trust_but_empty_xff_falls_back_to_peer():
    ip = _resolve_client_ip(xff=None, peer="9.9.9.9", trust=True, proxy_count=1)
    assert ip == "9.9.9.9"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_security_clientip.py -v`
Expected: FAIL — `ImportError: cannot import name '_resolve_client_ip'`.

- [ ] **Step 3: Add `trusted_proxy_count` setting**

In `app/core/config.py`, add right after the `trust_forwarded_for` line (added in Plan A Task 4):

```python
    trusted_proxy_count: int = 0                   # # of trusted proxies in front of the app
```

- [ ] **Step 4: Add the pure resolver and rewire `client_ip`**

In `app/core/dependencies.py`, add this pure helper above `client_ip`:

```python
def _resolve_client_ip(xff: str | None, peer: str, *, trust: bool, proxy_count: int) -> str:
    if trust and xff:
        parts = [p.strip() for p in xff.split(",") if p.strip()]
        if parts:
            # Take the entry the closest trusted proxy observed: count from the right.
            idx = min(max(proxy_count, 1), len(parts))
            return parts[-idx]
    return peer
```

Then replace the body of `client_ip` (the version from Plan A Task 4) with:

```python
def client_ip(request: Request) -> str:
    settings = get_settings()
    peer = request.client.host if request.client else "unknown"
    return _resolve_client_ip(
        request.headers.get("x-forwarded-for"),
        peer,
        trust=settings.trust_forwarded_for,
        proxy_count=settings.trusted_proxy_count,
    )
```

- [ ] **Step 5: Run test to verify it passes**

Run: `pytest tests/test_security_clientip.py -v`
Expected: all 4 PASS.

- [ ] **Step 6: Re-run the XFF-spoof test from Plan A and full suite**

Run: `pytest tests/test_security_ratelimit.py tests/test_security_clientip.py -q && pytest -q`
Expected: all PASS — default `trust_forwarded_for=False` still ignores XFF, so the spoof test from Plan A holds.

- [ ] **Step 7: Update audit report F2 status**

In `docs/superpowers/security/2026-06-11-audit-report.md`, change F2's Status to `CLOSED` and Remediation cell to `Proxy-aware client IP: XFF only trusted when trust_forwarded_for=True, parsed by trusted_proxy_count from the right. Tests: tests/test_security_ratelimit.py + tests/test_security_clientip.py`.

- [ ] **Step 8: Commit**

```bash
git add app/core/config.py app/core/dependencies.py tests/test_security_clientip.py docs/superpowers/security/2026-06-11-audit-report.md
git commit -m "feat: proxy-aware client IP resolution closes XFF rate-limit bypass (F2)"
```

---

## Self-Review

- **Spec coverage:** F3 (Task 1), F2 completion (Task 2). Both findings deferred from Plan A are now closed.
- **Placeholders:** none — full code in every step. Task 1 Step 5 adapts to the existing `app/main.py` lifespan; reader is told to read the file first and not duplicate an existing lifespan.
- **Type/name consistency:** `validate_security_config(settings)` signature matches its test and lifespan call. `_resolve_client_ip(xff, peer, *, trust, proxy_count)` keyword-only signature matches every test call. `trusted_proxy_count` defined (Task 2 Step 3) before use (Step 4). `environment` defined (Task 1 Step 3) before use.
- **Dependency:** explicitly requires Plan A executed first (uses `trust_forwarded_for` and the opt-in `client_ip`).
