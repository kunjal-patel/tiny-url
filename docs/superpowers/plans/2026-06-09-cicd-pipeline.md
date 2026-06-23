# CI/CD Pipeline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a GitHub Actions CI/CD pipeline that lints-checks, runs the full pytest suite against ephemeral Postgres + Redis, builds the Docker image, and (on `main`) publishes it to GitHub Container Registry — with a deploy stage gated behind validated secrets.

**Architecture:** A single workflow file (`.github/workflows/ci-cd.yml`) with three jobs that run in sequence via `needs:`. `test` spins up a Postgres service container and runs pytest (Redis is faked in tests, so no Redis service is needed). `build` builds and pushes the image to GHCR using the repo-scoped `GITHUB_TOKEN`. `deploy` runs only on `main`, first validating that required runtime config keys (the `.env` contract) are present in secrets, then performing the deploy. To make the hardcoded test DB URL configurable in CI, `tests/conftest.py` is changed to read `TEST_DATABASE_URL` from the environment with the current value as the default.

**Tech Stack:** GitHub Actions, Docker / `docker/build-push-action`, GitHub Container Registry (ghcr.io), Python 3.12, pytest + pytest-asyncio, PostgreSQL 16 service container.

---

## File Structure

| File | Responsibility | Action |
|------|----------------|--------|
| `tests/conftest.py` | Test fixtures; currently hardcodes `TEST_DB_URL` to port 5433 | **Modify** — read `TEST_DATABASE_URL` env var, fall back to existing literal |
| `.github/workflows/ci-cd.yml` | The whole pipeline: test → build → deploy | **Create** |
| `scripts/validate-env.sh` | Reusable check that required runtime config keys are set (the `.env` contract); used by the deploy job and runnable locally | **Create** |
| `docs/DEPLOYMENT.md` | Human-facing notes: required secrets, how the pipeline maps to the compose stack, how to deploy | **Create** |

**Design note — Redis:** `tests/conftest.py` uses `fakeredis.aioredis`, so CI needs **no** Redis service container. Only Postgres is required. Do not add a Redis service to the `test` job.

**Design note — required config keys (the `.env` contract):** The app's runtime config (`app/config.py`) needs these to run in production: `DATABASE_URL`, `REDIS_URL`, `BASE_URL`, `JWT_SECRET`. `validate-env.sh` checks exactly these four and additionally rejects the known-insecure default `JWT_SECRET=dev-secret-change-me`.

---

### Task 1: Make the test DB URL configurable for CI

The CI Postgres service is reachable at `localhost:5432`, but `tests/conftest.py` hardcodes `localhost:5433`. Read the URL from an env var so CI can override it without touching the local-dev default.

**Files:**
- Modify: `tests/conftest.py:9`

- [ ] **Step 1: Read the current line to confirm exact text**

Run: `sed -n '1,12p' tests/conftest.py`
Expected: line 9 is exactly `TEST_DB_URL = "postgresql+asyncpg://postgres:postgres@localhost:5433/urlshortener_test"`

- [ ] **Step 2: Add the `os` import and make `TEST_DB_URL` env-overridable**

Replace the top of `tests/conftest.py`. Change the import block and the `TEST_DB_URL` assignment.

Find (lines 1-9):

```python
import pytest
import fakeredis.aioredis
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine, AsyncSession
from app.db import Base, get_session
from app.redis_client import get_redis
from app.main import app

TEST_DB_URL = "postgresql+asyncpg://postgres:postgres@localhost:5433/urlshortener_test"
```

Replace with:

```python
import os

import pytest
import fakeredis.aioredis
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine, AsyncSession
from app.db import Base, get_session
from app.redis_client import get_redis
from app.main import app

# CI overrides this via TEST_DATABASE_URL (its Postgres listens on 5432);
# local dev keeps the 5433 default from docker-compose port remap.
TEST_DB_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://postgres:postgres@localhost:5433/urlshortener_test",
)
```

- [ ] **Step 3: Verify the local suite still passes (default URL unchanged)**

Ensure the local Postgres is up first: `docker compose up -d db` (host port 5433).

Run: `.venv/bin/pytest -q`
Expected: PASS — same result as before this change; the default value is identical to the old literal, so local behavior is unchanged.

- [ ] **Step 4: Verify the override is actually honored**

Run: `TEST_DATABASE_URL="postgresql+asyncpg://postgres:postgres@localhost:9999/nope" .venv/bin/pytest tests/test_shorten.py -q`
Expected: FAIL with a connection error mentioning port `9999` — proves the env var overrides the default. (Revert by simply not setting the var; do not commit any state from this run.)

- [ ] **Step 5: Commit**

```bash
git add tests/conftest.py
git commit -m "test: make test DB URL configurable via TEST_DATABASE_URL for CI"
```

---

### Task 2: Add the env-validation script

A small, dependency-free script that asserts the four required runtime config keys are set and that `JWT_SECRET` is not the insecure dev default. Used by the deploy job and runnable locally before any manual deploy.

**Files:**
- Create: `scripts/validate-env.sh`

- [ ] **Step 1: Create the script**

```bash
#!/usr/bin/env bash
# Validates that the required runtime config keys (the .env contract) are
# present and non-default. Reads them from the current environment.
# Usage:
#   scripts/validate-env.sh                 # validate current environment
#   set -a && . ./.env && set +a && scripts/validate-env.sh   # validate a .env file
set -euo pipefail

REQUIRED_KEYS=(DATABASE_URL REDIS_URL BASE_URL JWT_SECRET)
INSECURE_JWT_DEFAULT="dev-secret-change-me"

missing=()
for key in "${REQUIRED_KEYS[@]}"; do
  if [ -z "${!key:-}" ]; then
    missing+=("$key")
  fi
done

if [ "${#missing[@]}" -gt 0 ]; then
  echo "ERROR: missing required config keys: ${missing[*]}" >&2
  exit 1
fi

if [ "${JWT_SECRET}" = "${INSECURE_JWT_DEFAULT}" ]; then
  echo "ERROR: JWT_SECRET is the insecure dev default; set a real secret" >&2
  exit 1
fi

echo "OK: all required config keys present and JWT_SECRET is non-default"
```

- [ ] **Step 2: Make it executable**

Run: `chmod +x scripts/validate-env.sh`

- [ ] **Step 3: Verify it fails when a key is missing**

Run: `env -i BASE_URL=x REDIS_URL=x JWT_SECRET=real bash scripts/validate-env.sh; echo "exit=$?"`
Expected: prints `ERROR: missing required config keys: DATABASE_URL` to stderr and `exit=1`.

- [ ] **Step 4: Verify it rejects the insecure JWT default**

Run: `env -i DATABASE_URL=x REDIS_URL=x BASE_URL=x JWT_SECRET=dev-secret-change-me bash scripts/validate-env.sh; echo "exit=$?"`
Expected: prints `ERROR: JWT_SECRET is the insecure dev default; set a real secret` and `exit=1`.

- [ ] **Step 5: Verify it passes with a valid environment**

Run: `env -i DATABASE_URL=x REDIS_URL=x BASE_URL=x JWT_SECRET=a-real-secret bash scripts/validate-env.sh; echo "exit=$?"`
Expected: prints `OK: all required config keys present and JWT_SECRET is non-default` and `exit=0`.

- [ ] **Step 6: Commit**

```bash
git add scripts/validate-env.sh
git commit -m "chore: add validate-env.sh enforcing the .env config contract"
```

---

### Task 3: Add the CI/CD workflow — `test` job

Create the workflow with the first job: run pytest against an ephemeral Postgres service container. This job runs on every push and PR. Build and deploy jobs are added in later tasks.

**Files:**
- Create: `.github/workflows/ci-cd.yml`

- [ ] **Step 1: Create the workflow with the `test` job**

```yaml
name: CI/CD

on:
  push:
    branches: [main]
  pull_request:
    branches: [main]

jobs:
  test:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: postgres:16
        env:
          POSTGRES_USER: postgres
          POSTGRES_PASSWORD: postgres
          POSTGRES_DB: urlshortener_test
        ports:
          - 5432:5432
        options: >-
          --health-cmd "pg_isready -U postgres"
          --health-interval 3s
          --health-timeout 3s
          --health-retries 10
    env:
      # conftest.py reads this (Task 1); CI Postgres listens on 5432, not 5433.
      TEST_DATABASE_URL: postgresql+asyncpg://postgres:postgres@localhost:5432/urlshortener_test
    steps:
      - uses: actions/checkout@v4

      - name: Set up Python 3.12
        uses: actions/setup-python@v5
        with:
          python-version: "3.12"

      - name: Install package with dev extras
        run: pip install -e ".[dev]"

      - name: Run tests
        run: pytest -q
```

- [ ] **Step 2: Validate the YAML parses**

Run: `python3.12 -c "import yaml; yaml.safe_load(open('.github/workflows/ci-cd.yml'))" && echo OK`
Expected: prints `OK` (no parse error). If `yaml` is missing, run `.venv/bin/python -c "import yaml; ..."` instead (PyYAML ships transitively).

- [ ] **Step 3: Confirm the test command matches local reality**

The workflow uses bare `pytest` (the `setup-python` env puts it on PATH). Confirm the same invocation passes locally with the CI-style env var and a Postgres DB named `urlshortener_test`:

Run: `docker compose up -d db && TEST_DATABASE_URL="postgresql+asyncpg://postgres:postgres@localhost:5433/urlshortener_test" .venv/bin/pytest -q`
Expected: PASS. (Local uses 5433; CI uses 5432 — both via the same env var.)

- [ ] **Step 4: Commit**

```bash
git add .github/workflows/ci-cd.yml
git commit -m "ci: add GitHub Actions test job (pytest + ephemeral postgres)"
```

---

### Task 4: Add the `build` job — build & push image to GHCR

Add a job that builds the Docker image and pushes it to GitHub Container Registry, tagged with the commit SHA and `latest`. Runs only after `test` passes, and only on pushes to `main` (PRs build is unnecessary for this POC and would need extra permissions). Uses the built-in `GITHUB_TOKEN` — no extra secrets.

**Files:**
- Modify: `.github/workflows/ci-cd.yml`

- [ ] **Step 1: Append the `build` job**

Add this job under `jobs:` after the `test` job (same indentation level as `test`):

```yaml
  build:
    needs: test
    if: github.event_name == 'push' && github.ref == 'refs/heads/main'
    runs-on: ubuntu-latest
    permissions:
      contents: read
      packages: write
    steps:
      - uses: actions/checkout@v4

      - name: Log in to GitHub Container Registry
        uses: docker/login-action@v3
        with:
          registry: ghcr.io
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}

      - name: Build and push image
        uses: docker/build-push-action@v6
        with:
          context: .
          push: true
          tags: |
            ghcr.io/${{ github.repository }}:${{ github.sha }}
            ghcr.io/${{ github.repository }}:latest
```

- [ ] **Step 2: Validate the YAML still parses**

Run: `python3.12 -c "import yaml; yaml.safe_load(open('.github/workflows/ci-cd.yml'))" && echo OK`
Expected: prints `OK`.

- [ ] **Step 3: Sanity-check that the Dockerfile builds locally**

The build job builds the same `Dockerfile` at repo root. Confirm it builds before relying on CI:

Run: `docker build -t url-shortener:citest .`
Expected: build succeeds, ending with a successfully built/tagged image. (This proves the `context: .` build in CI will work.)

- [ ] **Step 4: Commit**

```bash
git add .github/workflows/ci-cd.yml
git commit -m "ci: add build job publishing image to GHCR on main"
```

---

### Task 5: Add the `deploy` job — gated on validated secrets

Add a deploy job that runs only on `main` after `build`. It first validates the required runtime config keys (the `.env` contract) are present in secrets using `scripts/validate-env.sh`, then runs the deploy. Because this POC has no provisioned target host, the deploy step is a clearly-marked placeholder that documents the contract and exits successfully; swapping in a real deploy command later requires no other change.

**Files:**
- Modify: `.github/workflows/ci-cd.yml`

- [ ] **Step 1: Append the `deploy` job**

Add this job under `jobs:` after the `build` job:

```yaml
  deploy:
    needs: build
    if: github.event_name == 'push' && github.ref == 'refs/heads/main'
    runs-on: ubuntu-latest
    environment: production
    env:
      DATABASE_URL: ${{ secrets.DATABASE_URL }}
      REDIS_URL: ${{ secrets.REDIS_URL }}
      BASE_URL: ${{ secrets.BASE_URL }}
      JWT_SECRET: ${{ secrets.JWT_SECRET }}
    steps:
      - uses: actions/checkout@v4

      - name: Validate deployment config (the .env contract)
        run: bash scripts/validate-env.sh

      - name: Deploy
        run: |
          echo "Deploying ghcr.io/${{ github.repository }}:${{ github.sha }}"
          # PLACEHOLDER: no target host is provisioned for this POC.
          # Replace this step with the real deploy, e.g. SSH + `docker compose pull && up -d`,
          # or `flyctl deploy`, etc. The image is already published to GHCR by the build job,
          # and the four required config keys above are validated and available as env vars.
          echo "Deploy step is a placeholder — image is published; wire a target host here."
```

- [ ] **Step 2: Validate the YAML still parses**

Run: `python3.12 -c "import yaml; yaml.safe_load(open('.github/workflows/ci-cd.yml'))" && echo OK`
Expected: prints `OK`.

- [ ] **Step 3: Verify the validation gate behaves with empty secrets (local simulation)**

Simulate the case where production secrets are unset (GitHub passes empty strings for missing secrets):

Run: `env -i bash -c 'DATABASE_URL= REDIS_URL= BASE_URL= JWT_SECRET= bash scripts/validate-env.sh'; echo "exit=$?"`
Expected: `ERROR: missing required config keys: DATABASE_URL REDIS_URL BASE_URL JWT_SECRET` and `exit=1` — confirms the deploy job will fail fast if secrets aren't configured.

- [ ] **Step 4: Commit**

```bash
git add .github/workflows/ci-cd.yml
git commit -m "ci: add deploy job gated on validated production secrets"
```

---

### Task 6: Document the pipeline and required secrets

Write `docs/DEPLOYMENT.md` so a new engineer can configure secrets and understand the pipeline without reading YAML.

**Files:**
- Create: `docs/DEPLOYMENT.md`

- [ ] **Step 1: Create the doc**

```markdown
# Deployment

CI/CD runs via GitHub Actions: [`.github/workflows/ci-cd.yml`](../.github/workflows/ci-cd.yml).

## Pipeline

Three jobs run in sequence (each `needs:` the previous):

1. **test** — every push & PR to `main`. Installs the package with dev extras and
   runs `pytest` against an ephemeral Postgres 16 service container. Redis is faked
   in tests (`fakeredis`), so no Redis service is needed. The test DB URL is supplied
   via `TEST_DATABASE_URL` (CI Postgres listens on `localhost:5432`; local dev uses `5433`).
2. **build** — on push to `main` only. Builds the root `Dockerfile` and pushes the image
   to GitHub Container Registry as `ghcr.io/<owner>/<repo>:<sha>` and `:latest`, using the
   built-in `GITHUB_TOKEN` (no extra secret required).
3. **deploy** — on push to `main` only, in the `production` environment. Validates the
   required runtime config keys via `scripts/validate-env.sh`, then runs the deploy step.

## Required secrets (production environment)

Set these as **Environment secrets** under the `production` environment
(Settings → Environments → production → Secrets). They are the `.env` contract the
app needs at runtime:

| Secret | Example | Notes |
|--------|---------|-------|
| `DATABASE_URL` | `postgresql+asyncpg://user:pass@host:5432/urlshortener` | async driver |
| `REDIS_URL` | `redis://host:6379/0` | |
| `BASE_URL` | `https://sho.rt` | used to build short URLs |
| `JWT_SECRET` | (a long random string) | must NOT be `dev-secret-change-me` |

The deploy job fails fast if any key is missing or if `JWT_SECRET` is the insecure default.

## Validating config locally before a manual deploy

```bash
set -a && . ./.env && set +a
scripts/validate-env.sh
```

## Wiring a real deploy target

The **deploy** job's `Deploy` step is currently a placeholder (no host is provisioned for
this POC). The image is already published to GHCR and the four config keys are validated and
available as env vars in that step. Replace the placeholder with your real deploy command, e.g.
SSH to a host and `docker compose pull && docker compose up -d`, or `flyctl deploy`. No other
part of the pipeline needs to change.
```

- [ ] **Step 2: Verify links resolve**

Run: `test -f .github/workflows/ci-cd.yml && test -f scripts/validate-env.sh && echo "links OK"`
Expected: prints `links OK` (the two files the doc links to exist).

- [ ] **Step 3: Commit**

```bash
git add docs/DEPLOYMENT.md
git commit -m "docs: document CI/CD pipeline and required deploy secrets"
```

---

## Self-Review

**Spec coverage** (CI/CD pipeline that builds, tests, deploys; secrets via `.env` contract):
- Build → Task 4 (GHCR image build/push). ✓
- Test → Task 3 (pytest + Postgres service); Task 1 makes the test DB URL CI-overridable. ✓
- Deploy → Task 5 (gated deploy job). ✓
- `.env` secrets contract → Task 2 (`validate-env.sh` checks the four required keys + rejects the dev JWT default), enforced in Task 5; documented in Task 6. ✓

**Placeholder scan:** The only intentional "placeholder" is the deploy command in Task 5 — unavoidable because no target host exists for this POC; it is explicitly documented as such in both the workflow comment and `docs/DEPLOYMENT.md`, and exits successfully. No "TBD"/"add error handling"/"write tests for the above" placeholders remain; every code/YAML step contains complete content.

**Type/name consistency:**
- Env var name `TEST_DATABASE_URL` is identical in Task 1 (conftest), Task 3 (workflow `env`), and Task 6 (doc). ✓
- Required keys `DATABASE_URL`, `REDIS_URL`, `BASE_URL`, `JWT_SECRET` are identical across Task 2 (`REQUIRED_KEYS`), Task 5 (job `env`), and Task 6 (table). ✓
- Insecure default `dev-secret-change-me` matches `app/config.py`'s `jwt_secret` default. ✓
- Test DB name `urlshortener_test` matches the existing conftest literal in Task 3's service `POSTGRES_DB`. ✓
- Image ref `ghcr.io/${{ github.repository }}` is identical in Task 4 (build) and Task 5 (deploy echo). ✓
