# Security Audit Report — URL Shortener

**Date:** 2026-06-11
**Scope:** Local application (FastAPI backend) owned by the tester. Authorized self-assessment. No live AWS infra in scope.
**Method:** Source review + deterministic functional security tests (pytest).

## Findings

| ID | Title | Severity | Status | Evidence / Test | Remediation |
|----|-------|----------|--------|-----------------|-------------|
| F1 | `optional_user` / JWT decode lacks claim hardening — malformed `sub` or missing claims raise a 500 instead of 401 | Medium | CLOSED | `tests/test_security_jwt.py` | Hardened in app/core/security.py + dependencies.py; regression-locked by tests/test_security_jwt.py |
| F2 | `X-Forwarded-For` trusted unconditionally → rate-limit bypass via header spoofing | High | PARTIALLY CLOSED | `tests/test_security_ratelimit.py` | XFF trust now opt-in (trust_forwarded_for, default False) — see app/core/dependencies.py; proxy-aware handling completed in Plan B Task 2 |
| F3 | Default `jwt_secret` and `screening_fail_open=True` ship as defaults with no startup guard | High | OPEN | n/a (config review) | Plan B Task 3 |
| F4 | Destinations to private/loopback/metadata IPs are shortenable | Medium | ACCEPTED RISK | `tests/test_security_redirect.py` | Accepted per product decision 2026-06-11; shortener intentionally allows any http(s) host |
| F5 | Redirect cache could serve a deleted link | Low | OPEN | `tests/test_security_redirect.py` | Deletion invalidates cache; regression-locked by test |
| F6 | CI has no SAST / dependency / secret scanning gates | Medium | OPEN | n/a | Plan C |

## Notes

Each finding's status is updated to CLOSED/VERIFIED as its test lands and (where applicable) its remediation merges. F4 is retained as an accepted risk with an explicit test asserting the allowed behavior, so any future change to that behavior is caught.
