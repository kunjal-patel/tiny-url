# SonarQube Integration Design

**Date:** 2026-06-11
**Status:** Approved (pending user spec review)

## Goal

Integrate a self-hosted SonarQube server into the URL shortener so every push/PR to `main`
is analyzed for code quality (bugs, code smells, vulnerabilities, security hotspots,
duplication) and test coverage across both the FastAPI backend (`app/`) and the React/TS
frontend (`frontend/src`). A failing Quality Gate blocks the build and deploy.

## Scope (locked decisions, 2026-06-11)

- **Backend:** self-hosted SonarQube server. CI authenticates with `SONAR_HOST_URL` + `SONAR_TOKEN`
  GitHub secrets. A local `sonarqube` service is added to the existing `docker-compose.yml`
  for on-demand local analysis at `http://localhost:9000`.
- **Quality Gate:** enforced. The CI `sonarqube` job runs with `-Dsonar.qualitygate.wait=true`;
  the `build` job depends on it, so a gate failure (code quality below threshold) blocks
  the image build and deploy.
- **Coverage:** both code-bases. `pytest-cov` produces `coverage.xml` (Cobertura) for `app/`;
  vitest with `@vitest/coverage-v8` produces `frontend/coverage/lcov.info`. Both are fed to Sonar.
- **Project key / name:** `url-shortener` for both (overridable later).

## Architecture

The existing `test` job already runs pytest and vitest. It is extended to also produce coverage
reports and upload them as build artifacts. A new `sonarqube` job downloads those artifacts and
runs the SonarQube scanner, which reads `sonar-project.properties`, uploads analysis to the
server, and waits for the Quality Gate result. `build` gains a dependency on `sonarqube`.

```
test (pytest --cov, vitest --coverage)
  └── uploads coverage.xml + frontend/coverage/lcov.info as artifacts
        │
security (bandit, pip-audit, gitleaks)   [existing, parallel]
        │
sonarqube (download artifacts → sonar-scanner → qualitygate.wait)
        │
build  needs: [test, security, sonarqube]   ← gate failure stops here
        │
deploy needs: build
```

## Components / File Changes

| File | Responsibility |
|------|----------------|
| `docker-compose.yml` | Add `sonarqube` (`sonarqube:lts-community`, :9000) + `sonarqube-db` (Postgres 16) for local analysis. Separate DB from the app's. |
| `sonar-project.properties` (new, repo root) | Single source of project key, sources (`app,frontend/src`), tests, coverage report paths, language settings, exclusions. |
| `pyproject.toml` | Add `pytest-cov` to `[project.optional-dependencies].dev`. |
| `frontend/package.json` | Add `@vitest/coverage-v8` devDependency + `test:coverage` script. |
| `frontend/vite.config.ts` | Add vitest `coverage` config (provider `v8`, reporters `lcov`+`text`, `reportsDirectory: ./coverage`). |
| `.github/workflows/ci-cd.yml` | `test` job emits + uploads coverage; new `sonarqube` job; `build` `needs: [test, security, sonarqube]`. |
| `.gitignore` | Ignore `coverage.xml`, `.coverage`, `frontend/coverage/`. |
| `README` note / docs | Document the two CI secrets and local Sonar bring-up. |

## Data Flow

1. `pytest --cov=app --cov-report=xml --cov-report=term` → `coverage.xml` at repo root.
2. `vitest run --coverage` (frontend) → `frontend/coverage/lcov.info`.
3. `test` job uploads both as a `coverage-reports` artifact.
4. `sonarqube` job downloads the artifact, restoring `coverage.xml` and `frontend/coverage/lcov.info`.
5. `sonarqube-scan-action` reads `sonar-project.properties`, uploads to `SONAR_HOST_URL`,
   and with `qualitygate.wait=true` polls until the gate result is known.
6. Gate fail → job exits non-zero → `build` (and therefore `deploy`) is skipped.

## sonar-project.properties (content)

```properties
sonar.projectKey=url-shortener
sonar.projectName=url-shortener

# Analyzed sources
sonar.sources=app,frontend/src
sonar.tests=tests,frontend/src

# A path can't be in both sources and tests for the same inclusion, so scope tests by pattern.
sonar.test.inclusions=tests/**/*.py,frontend/src/**/*.test.ts,frontend/src/**/*.test.tsx
sonar.exclusions=migrations/**,**/node_modules/**,frontend/dist/**,.venv/**,loadtest/**,**/__pycache__/**

# Coverage
sonar.python.version=3.12
sonar.python.coverage.reportPaths=coverage.xml
sonar.javascript.lcov.reportPaths=frontend/coverage/lcov.info
sonar.coverage.exclusions=tests/**,frontend/src/**/*.test.ts,frontend/src/**/*.test.tsx,frontend/src/test/**

sonar.sourceEncoding=UTF-8
```

## Testing / Verification Approach

This is infrastructure and configuration, so verification is command-output based rather than
unit tests:

- Backend coverage command produces a non-empty `coverage.xml` containing `<coverage`.
- Frontend coverage command produces a non-empty `frontend/coverage/lcov.info`.
- `sonar-project.properties` parses as a valid Java-properties file (no duplicate keys, no syntax errors).
- The `sonarqube` compose service starts and `http://localhost:9000/api/system/status` reports `UP`.
- `.github/workflows/ci-cd.yml` is valid YAML and `build.needs` includes `sonarqube`.

## Out of Scope

- Provisioning a production SonarQube server (the user supplies `SONAR_HOST_URL`/`SONAR_TOKEN`).
- Custom Quality Gate definitions (use the server's default "Sonar way" gate initially).
- PR decoration / branch analysis beyond the default `main` analysis.
