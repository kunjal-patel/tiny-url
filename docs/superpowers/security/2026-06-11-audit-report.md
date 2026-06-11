# Security Audit Report — URL Shortener

**Date:** 2026-06-11
**Scope:** Local application (FastAPI backend) owned by the tester. Authorized self-assessment. No live AWS infra in scope.
**Method:** Source review + deterministic functional security tests (pytest).

## Findings

| ID | Title | Severity | Status | Evidence / Test | Remediation |
|----|-------|----------|--------|-----------------|-------------|
| F1 | `optional_user` / JWT decode lacks claim hardening — malformed `sub` or missing claims raise a 500 instead of 401 | Medium | CLOSED | `tests/test_security_jwt.py` | Hardened in app/core/security.py + dependencies.py; regression-locked by tests/test_security_jwt.py |
| F2 | `X-Forwarded-For` trusted unconditionally → rate-limit bypass via header spoofing | High | CLOSED | `tests/test_security_ratelimit.py` + `tests/test_security_clientip.py` | Proxy-aware client IP: XFF only trusted when trust_forwarded_for=True, parsed by trusted_proxy_count from the right (app/core/dependencies.py:_resolve_client_ip) |
| F3 | Default `jwt_secret` and `screening_fail_open=True` ship as defaults with no startup guard | High | CLOSED | `tests/test_security_config.py` | validate_security_config() in app/core/config.py, called from app/main.py lifespan; rejects default secret / fail-open outside dev |
| F4 | Destinations to private/loopback/metadata IPs are shortenable | Medium | ACCEPTED RISK | `tests/test_security_redirect.py` | Accepted per product decision 2026-06-11; shortener intentionally allows any http(s) host |
| F5 | Redirect cache could serve a deleted link | Low | VERIFIED OK | `tests/test_security_redirect.py` | Deletion invalidates cache (link_service.delete_link → cache.invalidate); regression-locked by test_deleted_link_not_served_from_cache |
| F6 | CI has no SAST / dependency / secret scanning gates | Medium | CLOSED | n/a | `security` job in .github/workflows/ci-cd.yml runs bandit + pip-audit + gitleaks; build depends on [test, security] so findings block the image. Allowlist: .gitleaks.toml |
| F7 | `urlnorm` prepends `https://` to schemeless input, so `javascript:alert(1)` is stored as `https://javascript:alert(1)` (a malformed but non-executable destination) | Low | NOTED / ACCEPTED | `tests/test_security_redirect.py::test_schemeless_dangerous_token_is_coerced_to_https` | Not an XSS/script vector (resulting scheme is https, not javascript:). Discovered during testing 2026-06-11. Accepted as low risk; behavior locked by test. Future hardening could reject inputs whose pre-scheme token contains a colon. |

## Notes

Each finding's status is updated to CLOSED/VERIFIED as its test lands and (where applicable) its remediation merges. F4 is retained as an accepted risk with an explicit test asserting the allowed behavior, so any future change to that behavior is caught.

## CI Security Gates

The `security` job in `.github/workflows/ci-cd.yml` runs on every push and PR to `main`:
- **bandit** — Python SAST, fails on medium+ severity (`-ll`), config in `pyproject.toml`. (One Low B105 finding — the `dev-secret-change-me` default — is below the gate and is the same placeholder guarded at startup by `validate_security_config`.)
- **pip-audit** — audits the installed runtime environment. Skips the local editable package (`--skip-editable`, not on PyPI) and ignores two tooling-only CVEs that are not shipped in the runtime image (`PYSEC-2026-196` → pip; `CVE-2025-71176` → pytest). Any new CVE in a shipped runtime dependency fails the job.
- **gitleaks** — secret scan over full history; allowlist in `.gitleaks.toml` covers only documented dev placeholders.

The `build` job depends on `[test, security]`, so a security finding blocks the image build and deploy.
