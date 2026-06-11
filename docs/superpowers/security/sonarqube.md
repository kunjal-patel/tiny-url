# SonarQube Integration

Code-quality + coverage analysis for the URL shortener (backend `app/`, frontend `frontend/src`).
A failing Quality Gate blocks the CI `build` and `deploy` jobs.

## Required GitHub repository secrets

| Secret | Description |
|--------|-------------|
| `SONAR_HOST_URL` | Base URL of the self-hosted SonarQube server (e.g. `https://sonar.example.com`). |
| `SONAR_TOKEN` | A SonarQube user/project analysis token with permission to analyze the `url-shortener` project. |

Set them under repo Settings → Secrets and variables → Actions.

## CI flow

1. `test` job runs pytest + vitest with coverage and uploads `coverage.xml` and
   `frontend/coverage/lcov.info` as the `coverage-reports` artifact.
2. `sonarqube` job downloads that artifact and runs the scanner with
   `-Dsonar.qualitygate.wait=true`.
3. `build` depends on `[test, security, sonarqube]`, so a failed Quality Gate stops the build.

## Local analysis

A local server is included in `docker-compose.yml`:

```bash
docker compose up -d sonarqube
# wait until http://localhost:9000/api/system/status reports {"status":"UP"} (first boot 1-3 min)
```

Log in at http://localhost:9000 (default admin/admin, change on first login), create a project
`url-shortener`, and generate a token. Then generate coverage and scan:

```bash
# backend coverage
source .venv/bin/activate && pytest --cov=app --cov-report=xml -q
# frontend coverage
( cd frontend && npm run test:coverage )
# scan (requires the sonar-scanner CLI or the docker scanner image)
docker run --rm --network=host \
  -e SONAR_HOST_URL=http://localhost:9000 \
  -e SONAR_TOKEN=<your-token> \
  -v "$PWD:/usr/src" sonarsource/sonar-scanner-cli
```

> Note: first SonarQube boot may require `sudo sysctl -w vm.max_map_count=262144` on Linux hosts
> (this host was already at 1048576). If the container stays in `STARTING`, check
> `docker compose logs sonarqube` for an Elasticsearch `max_map_count` error.
