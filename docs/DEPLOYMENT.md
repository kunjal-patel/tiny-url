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
