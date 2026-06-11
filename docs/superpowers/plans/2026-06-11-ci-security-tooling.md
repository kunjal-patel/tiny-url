# CI Security Tooling Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add automated security scanning gates to the GitHub Actions pipeline — Python SAST (bandit), dependency CVE audit (pip-audit), and secret scanning (gitleaks) — so a finding blocks the image build (F6).

**Architecture:** A new `security` job in `.github/workflows/ci-cd.yml` runs the three scanners in parallel-friendly steps. The existing `build` job's `needs:` is extended so it depends on both `test` and `security` — a security failure stops the image from being built and pushed. Bandit and pip-audit run from a small config in `pyproject.toml`; gitleaks runs via its official action. Known-accepted findings are suppressed narrowly via a checked-in `.gitleaks.toml` allowlist and bandit `skips`, kept auditable per the repo's "keep suppressions narrow and auditable" guardrail.

**Tech Stack:** GitHub Actions, bandit, pip-audit, gitleaks (gitleaks/gitleaks-action), Python 3.12.

---

## Environment Notes

- The workflow file is `.github/workflows/ci-cd.yml`. Current jobs: `test` → `build` (needs test) → `deploy` (needs build).
- Local dry-run of the scanners (optional, before pushing):
  - `pip install bandit pip-audit`
  - `bandit -c pyproject.toml -r app -q`
  - `pip-audit` (run inside the venv with deps installed)
- These tools are CI-only; do **not** add them to the `dev` extra unless you want them installed locally too. This plan installs them ad-hoc in the CI step.
- Commit messages follow conventional prefixes (`ci:`, `chore:`) per repo guardrails.

---

### Task 1: Bandit SAST configuration

**Files:**
- Modify: `pyproject.toml`

- [ ] **Step 1: Add a `[tool.bandit]` section**

In `pyproject.toml`, append this section at the end of the file:

```toml
[tool.bandit]
# Scan only first-party application code; tests use asserts and fixtures
# that legitimately trip bandit heuristics.
exclude_dirs = ["tests", ".venv", "migrations", "loadtest"]
# B101 (assert_used) is irrelevant for app code (we don't assert there); no skips needed yet.
# Add narrowly-scoped skips here with a comment justifying each, per repo guardrails.
```

- [ ] **Step 2: Verify bandit runs clean locally (if bandit available)**

Run: `pip install bandit -q && bandit -c pyproject.toml -r app -q`
Expected: exit code 0 (no high-severity findings). If bandit reports a finding, evaluate it: fix the code if real, or add a narrowly-justified `skips`/`# nosec <id> -- reason` with a comment. Do not blanket-skip.

- [ ] **Step 3: Commit**

```bash
git add pyproject.toml
git commit -m "ci: add bandit SAST configuration"
```

---

### Task 2: Add the `security` CI job

**Files:**
- Modify: `.github/workflows/ci-cd.yml`

- [ ] **Step 1: Add the `security` job**

In `.github/workflows/ci-cd.yml`, add this job after the `test` job block (before the `build` job). Match the existing two-space indentation under `jobs:`:

```yaml
  security:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0   # gitleaks needs full history to scan commits

      - name: Set up Python 3.12
        uses: actions/setup-python@v5
        with:
          python-version: "3.12"

      - name: Install security scanners
        run: pip install bandit pip-audit

      - name: Bandit SAST (fail on medium+ severity)
        run: bandit -c pyproject.toml -r app -ll -q

      - name: pip-audit (dependency CVEs)
        run: pip-audit --strict --progress-spinner off

      - name: Gitleaks secret scan
        uses: gitleaks/gitleaks-action@v2
        env:
          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}
```

Notes baked into the config:
- `bandit -ll` fails only on medium-and-above severity (avoids noise from low-confidence heuristics).
- `pip-audit --strict` fails the build on any known-vulnerable dependency.
- `gitleaks-action@v2` reads `.gitleaks.toml` (created in Task 3) for the allowlist.

- [ ] **Step 2: Make `build` depend on `security`**

In the `build` job, change its `needs:` line from `needs: test` to:

```yaml
    needs: [test, security]
```

- [ ] **Step 3: Validate the workflow YAML**

Run: `python -c "import yaml,sys; yaml.safe_load(open('.github/workflows/ci-cd.yml')); print('yaml ok')"`
Expected: prints `yaml ok`. (If `yaml` is missing: `pip install pyyaml -q` first.)

- [ ] **Step 4: Commit**

```bash
git add .github/workflows/ci-cd.yml
git commit -m "ci: add security job (bandit, pip-audit, gitleaks) gating build (F6)"
```

---

### Task 3: Gitleaks allowlist for known-safe strings

**Files:**
- Create: `.gitleaks.toml`

The repo intentionally contains placeholder/dev secrets (`dev-secret-change-me` in `app/core/config.py`, `postgres:postgres` test DSNs). These are not real secrets; allowlist them narrowly so gitleaks doesn't fail on them, while still catching genuine leaks.

- [ ] **Step 1: Create the allowlist**

Create `.gitleaks.toml`:

```toml
# Gitleaks config — extends the default rules, adds a narrow allowlist for
# the repo's intentional dev/test placeholder values. Keep entries specific
# and commented (repo guardrail: suppressions must be narrow and auditable).
title = "url-shortener gitleaks config"

[extend]
useDefault = true

[allowlist]
description = "Intentional dev/test placeholders — not real secrets"
regexes = [
  '''dev-secret-change-me''',                       # default jwt_secret in app/core/config.py (guarded at startup by validate_security_config)
  '''postgres:postgres@localhost''',                # local/CI test DB DSN
]
paths = [
  '''\.env\.example$''',                            # example env file, placeholders only
]
```

- [ ] **Step 2: Dry-run gitleaks locally (if available)**

Run: `gitleaks detect --config .gitleaks.toml --no-banner` (skip if gitleaks not installed locally — CI will run it)
Expected: `no leaks found`. If a real secret is flagged, remove the secret and rotate it; do **not** add it to the allowlist.

- [ ] **Step 3: Commit**

```bash
git add .gitleaks.toml
git commit -m "ci: gitleaks allowlist for intentional dev/test placeholders"
```

---

### Task 4: Document CI gates + close F6

**Files:**
- Modify: `docs/superpowers/security/2026-06-11-audit-report.md`

- [ ] **Step 1: Update the audit report**

In `docs/superpowers/security/2026-06-11-audit-report.md`, change F6's Status to `CLOSED` and Remediation cell to `security job in .github/workflows/ci-cd.yml runs bandit + pip-audit + gitleaks; build depends on [test, security] so findings block the image. Allowlist: .gitleaks.toml`.

Append a short section at the end of the report:

```markdown
## CI Security Gates

The `security` job in `.github/workflows/ci-cd.yml` runs on every push and PR to `main`:
- **bandit** — Python SAST, fails on medium+ severity (`-ll`), config in `pyproject.toml`.
- **pip-audit** — fails on any known-vulnerable dependency (`--strict`).
- **gitleaks** — secret scan over full history; allowlist in `.gitleaks.toml` covers only documented dev placeholders.

The `build` job depends on `[test, security]`, so a security finding blocks the image build and deploy.
```

- [ ] **Step 2: Commit**

```bash
git add docs/superpowers/security/2026-06-11-audit-report.md
git commit -m "docs: document CI security gates, close F6"
```

---

## Self-Review

- **Spec coverage:** F6 closed via bandit (Task 1–2), pip-audit (Task 2), gitleaks (Task 2–3); build gated on security (Task 2 Step 2); documented (Task 4).
- **Placeholders:** none — full YAML and TOML in every step. Local dry-run steps are explicitly marked skippable when the tool isn't installed (CI is the source of truth).
- **Consistency:** `security` job name referenced consistently in `needs: [test, security]`; `.gitleaks.toml` created (Task 3) and referenced by the action (Task 2) — the action reads it from repo root by default, no path wiring needed. Bandit config (`pyproject.toml` Task 1) referenced by `-c pyproject.toml` in the CI step (Task 2).
- **Guardrail alignment:** suppressions are narrow and commented per repo guardrail; conventional commit prefixes (`ci:`, `docs:`) used.
