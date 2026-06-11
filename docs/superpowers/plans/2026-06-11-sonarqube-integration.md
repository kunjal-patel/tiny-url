# SonarQube Integration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Integrate a self-hosted SonarQube server so every push/PR to `main` is analyzed for code quality and coverage across the FastAPI backend (`app/`) and React/TS frontend (`frontend/src`), with a failing Quality Gate blocking the build and deploy.

**Architecture:** The existing CI `test` job is extended to emit coverage (`coverage.xml` from pytest-cov, `frontend/coverage/lcov.info` from vitest-coverage-v8) and upload it as an artifact. A new `sonarqube` job downloads the artifact and runs the SonarQube scanner with `-Dsonar.qualitygate.wait=true` against `SONAR_HOST_URL`/`SONAR_TOKEN`. The `build` job gains `needs: sonarqube`. A local `sonarqube` service is added to `docker-compose.yml` for on-demand analysis.

**Tech Stack:** SonarQube (`sonarqube:lts-community`), sonar-scanner (`SonarSource/sonarqube-scan-action`), pytest-cov, `@vitest/coverage-v8`, GitHub Actions, Docker Compose.

---

## Environment Notes

- Repo root is the working directory. Backend venv: `source .venv/bin/activate`. Backend tests need Postgres on `localhost:5433` and the `urlshortener_test` DB (bring up with `docker compose up -d db redis` and `docker compose exec -T db createdb -U postgres urlshortener_test` if missing).
- Frontend commands run from `frontend/`: `npm install`, `npm run test`.
- The CI workflow is `.github/workflows/ci-cd.yml`. Current jobs: `test` → `build` (needs test, security) → `deploy`; plus a parallel `security` job. `build.needs` is currently `[test, security]`.
- This is config/infra work — verifications are command-output assertions, not unit tests.
- SonarQube server provisioning is out of scope; the user supplies `SONAR_HOST_URL` and `SONAR_TOKEN` as GitHub repository secrets. Local analysis uses the compose service at `http://localhost:9000`.

---

### Task 1: Backend coverage (pytest-cov)

**Files:**
- Modify: `pyproject.toml`
- Modify: `.gitignore`

- [ ] **Step 1: Add `pytest-cov` to the dev extra**

In `pyproject.toml`, in `[project.optional-dependencies]`, change the `dev` list to include `pytest-cov`. The current list is:

```toml
dev = [
  "pytest>=8.2",
  "pytest-asyncio>=0.23,<0.24",
  "httpx>=0.27",
  "fakeredis>=2.23",
]
```

Change it to:

```toml
dev = [
  "pytest>=8.2",
  "pytest-asyncio>=0.23,<0.24",
  "httpx>=0.27",
  "fakeredis>=2.23",
  "pytest-cov>=5.0",
]
```

- [ ] **Step 2: Install the new dev dependency**

Run: `source .venv/bin/activate && pip install -e ".[dev]" -q`
Expected: completes without error; `pytest-cov` is installed (`pip show pytest-cov` shows a version).

- [ ] **Step 3: Generate backend coverage and verify the report**

Run: `source .venv/bin/activate && pytest --cov=app --cov-report=xml --cov-report=term -q`
Expected: tests pass; a `coverage.xml` file is created at repo root. Verify:
`test -s coverage.xml && grep -q "<coverage" coverage.xml && echo "coverage.xml OK"`
Expected output: `coverage.xml OK`

- [ ] **Step 4: Ignore coverage artifacts**

In `.gitignore`, append these lines:

```
coverage.xml
.coverage
htmlcov/
```

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml .gitignore
git commit -m "test: add pytest-cov for backend coverage reporting"
```

---

### Task 2: Frontend coverage (vitest-coverage-v8)

**Files:**
- Modify: `frontend/package.json`
- Modify: `frontend/vite.config.ts`
- Modify: `.gitignore`

- [ ] **Step 1: Add the coverage provider dependency**

Run: `cd frontend && npm install -D @vitest/coverage-v8@^2.1.8 && cd ..`
Expected: installs without error (version matches the installed `vitest@^2.1.8`); `@vitest/coverage-v8` appears in `frontend/package.json` devDependencies.

- [ ] **Step 2: Add a `test:coverage` script**

In `frontend/package.json`, in the `scripts` object, add a `test:coverage` entry alongside the existing `test`/`test:watch`. The scripts currently include:

```json
    "test": "vitest run",
    "test:watch": "vitest"
```

Add after `test:watch` (remember the trailing comma on the line before):

```json
    "test:coverage": "vitest run --coverage"
```

- [ ] **Step 3: Configure vitest coverage**

Read `frontend/vite.config.ts` to find the existing `test: { ... }` block (vitest config). Add a `coverage` key inside that `test` block:

```ts
    coverage: {
      provider: 'v8',
      reporter: ['text', 'lcov'],
      reportsDirectory: './coverage',
      include: ['src/**/*.{ts,tsx}'],
      exclude: [
        'src/**/*.test.{ts,tsx}',
        'src/test/**',
        'src/main.tsx',
        'src/vite-env.d.ts',
      ],
    },
```

If `frontend/vite.config.ts` has no `test:` block (vitest config lives elsewhere), instead create/locate the vitest config and add the same `test.coverage` block. The `test` block almost certainly exists because the project already runs `vitest run`; add `coverage` as a sibling of the existing `environment`/`setupFiles` keys.

- [ ] **Step 4: Generate frontend coverage and verify the report**

Run: `cd frontend && npm run test:coverage && cd ..`
Expected: tests pass; `frontend/coverage/lcov.info` is created. Verify:
`test -s frontend/coverage/lcov.info && echo "lcov.info OK"`
Expected output: `lcov.info OK`

- [ ] **Step 5: Ignore frontend coverage artifacts**

In `.gitignore`, append:

```
frontend/coverage/
```

- [ ] **Step 6: Commit**

```bash
git add frontend/package.json frontend/package-lock.json frontend/vite.config.ts .gitignore
git commit -m "test: add vitest v8 coverage for frontend"
```

---

### Task 3: sonar-project.properties

**Files:**
- Create: `sonar-project.properties`

- [ ] **Step 1: Create the Sonar project configuration**

Create `sonar-project.properties` at repo root with this exact content:

```properties
sonar.projectKey=url-shortener
sonar.projectName=url-shortener

# Analyzed sources
sonar.sources=app,frontend/src
sonar.tests=tests,frontend/src

# Scope which files under the source roots count as tests
sonar.test.inclusions=tests/**/*.py,frontend/src/**/*.test.ts,frontend/src/**/*.test.tsx
sonar.exclusions=migrations/**,**/node_modules/**,frontend/dist/**,.venv/**,loadtest/**,**/__pycache__/**

# Coverage
sonar.python.version=3.12
sonar.python.coverage.reportPaths=coverage.xml
sonar.javascript.lcov.reportPaths=frontend/coverage/lcov.info
sonar.coverage.exclusions=tests/**,frontend/src/**/*.test.ts,frontend/src/**/*.test.tsx,frontend/src/test/**

sonar.sourceEncoding=UTF-8
```

- [ ] **Step 2: Verify the properties file parses (no duplicate keys / syntax errors)**

Run:
```bash
python3 -c "
import configparser
cp = configparser.ConfigParser()
with open('sonar-project.properties') as f:
    cp.read_string('[sonar]\n' + f.read())
keys = list(cp['sonar'].keys())
assert len(keys) == len(set(keys)), 'duplicate keys'
print('sonar-project.properties OK,', len(keys), 'keys')
"
```
Expected output: `sonar-project.properties OK, 10 keys`

- [ ] **Step 3: Commit**

```bash
git add sonar-project.properties
git commit -m "ci: add sonar-project.properties (backend + frontend, coverage paths)"
```

---

### Task 4: Local SonarQube server in docker-compose

**Files:**
- Modify: `docker-compose.yml`

- [ ] **Step 1: Add the `sonarqube` and `sonarqube-db` services**

In `docker-compose.yml`, add these two services under the top-level `services:` key (alongside `db`, `redis`, `app`, `frontend`). Match the existing two-space indentation:

```yaml
  sonarqube-db:
    image: postgres:16
    environment:
      POSTGRES_USER: sonar
      POSTGRES_PASSWORD: sonar
      POSTGRES_DB: sonar
    volumes:
      - sonarqube_db_data:/var/lib/postgresql/data

  sonarqube:
    image: sonarqube:lts-community
    depends_on:
      - sonarqube-db
    environment:
      SONAR_JDBC_URL: jdbc:postgresql://sonarqube-db:5432/sonar
      SONAR_JDBC_USERNAME: sonar
      SONAR_JDBC_PASSWORD: sonar
    ports:
      - "9000:9000"
    volumes:
      - sonarqube_data:/opt/sonarqube/data
      - sonarqube_extensions:/opt/sonarqube/extensions
      - sonarqube_logs:/opt/sonarqube/logs
```

- [ ] **Step 2: Add the named volumes**

In `docker-compose.yml`, add (or extend) a top-level `volumes:` key at the end of the file:

```yaml
volumes:
  sonarqube_db_data:
  sonarqube_data:
  sonarqube_extensions:
  sonarqube_logs:
```

If a `volumes:` key already exists, add the four entries to it instead of creating a second key.

- [ ] **Step 3: Validate the compose file**

Run: `docker compose config -q && echo "compose OK"`
Expected output: `compose OK` (no YAML/schema errors).

- [ ] **Step 4: Start SonarQube and wait for it to be UP**

Run:
```bash
docker compose up -d sonarqube
for i in $(seq 1 60); do
  status=$(curl -s http://localhost:9000/api/system/status 2>/dev/null | grep -o '"status":"[A-Z]*"' || true)
  echo "attempt $i: $status"
  echo "$status" | grep -q '"status":"UP"' && break
  sleep 5
done
curl -s http://localhost:9000/api/system/status | grep -q '"status":"UP"' && echo "SonarQube UP"
```
Expected: eventually prints `SonarQube UP` (first boot can take 1–3 minutes). If it never comes up, check `docker compose logs sonarqube` — a common cause is low `vm.max_map_count`; fix with `sudo sysctl -w vm.max_map_count=262144` and retry. Do not proceed until UP.

- [ ] **Step 5: Commit**

```bash
git add docker-compose.yml
git commit -m "ci: add local SonarQube + Postgres services to docker-compose"
```

---

### Task 5: CI — emit and upload coverage from the test job

**Files:**
- Modify: `.github/workflows/ci-cd.yml`

- [ ] **Step 1: Make the backend test step produce coverage**

In `.github/workflows/ci-cd.yml`, find the `test` job's "Run tests" step:

```yaml
      - name: Run tests
        run: pytest -q
```

Replace it with:

```yaml
      - name: Run backend tests with coverage
        run: pytest --cov=app --cov-report=xml --cov-report=term -q
```

- [ ] **Step 2: Add frontend test + coverage steps to the test job**

The `test` job currently only runs backend tests. Add frontend steps after the backend coverage step (still inside the `test` job's `steps:` list). Add:

```yaml
      - name: Set up Node
        uses: actions/setup-node@v4
        with:
          node-version: "20"

      - name: Install frontend deps
        working-directory: frontend
        run: npm ci

      - name: Run frontend tests with coverage
        working-directory: frontend
        run: npm run test:coverage
```

- [ ] **Step 3: Upload coverage reports as an artifact**

Add this as the last step of the `test` job:

```yaml
      - name: Upload coverage reports
        uses: actions/upload-artifact@v4
        with:
          name: coverage-reports
          path: |
            coverage.xml
            frontend/coverage/lcov.info
          if-no-files-found: error
```

- [ ] **Step 4: Validate the workflow YAML**

Run: `python3 -c "import yaml; yaml.safe_load(open('.github/workflows/ci-cd.yml')); print('yaml ok')"`
Expected output: `yaml ok`

- [ ] **Step 5: Commit**

```bash
git add .github/workflows/ci-cd.yml
git commit -m "ci: produce and upload backend + frontend coverage in test job"
```

---

### Task 6: CI — SonarQube job gating the build

**Files:**
- Modify: `.github/workflows/ci-cd.yml`

- [ ] **Step 1: Add the `sonarqube` job**

In `.github/workflows/ci-cd.yml`, add this job after the `security` job and before the `build` job (match two-space indentation under `jobs:`):

```yaml
  sonarqube:
    needs: test
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0   # full history for accurate new-code analysis

      - name: Download coverage reports
        uses: actions/download-artifact@v4
        with:
          name: coverage-reports

      - name: SonarQube scan (waits for Quality Gate)
        uses: SonarSource/sonarqube-scan-action@v3
        env:
          SONAR_HOST_URL: ${{ secrets.SONAR_HOST_URL }}
          SONAR_TOKEN: ${{ secrets.SONAR_TOKEN }}
        with:
          args: >
            -Dsonar.qualitygate.wait=true
```

Notes:
- `download-artifact` restores `coverage.xml` to the repo root and `frontend/coverage/lcov.info` to its path (the artifact preserves directory structure), matching the paths in `sonar-project.properties`.
- `qualitygate.wait=true` makes the step block until the gate result is known and fail the job (non-zero exit) if the gate fails.

- [ ] **Step 2: Make `build` depend on `sonarqube`**

In the `build` job, change its `needs` line. It is currently:

```yaml
    needs: [test, security]
```

Change it to:

```yaml
    needs: [test, security, sonarqube]
```

- [ ] **Step 3: Validate the workflow YAML and the dependency wiring**

Run:
```bash
python3 -c "
import yaml
wf = yaml.safe_load(open('.github/workflows/ci-cd.yml'))
jobs = wf['jobs']
assert 'sonarqube' in jobs, 'sonarqube job missing'
assert jobs['sonarqube']['needs'] == 'test', jobs['sonarqube'].get('needs')
assert set(jobs['build']['needs']) == {'test','security','sonarqube'}, jobs['build']['needs']
print('workflow wiring OK')
"
```
Expected output: `workflow wiring OK`

- [ ] **Step 4: Commit**

```bash
git add .github/workflows/ci-cd.yml
git commit -m "ci: add SonarQube job; gate build on Quality Gate (blocks build on quality failure)"
```

---

### Task 7: Document secrets + local analysis

**Files:**
- Create: `docs/superpowers/security/sonarqube.md`

- [ ] **Step 1: Write the operator documentation**

Create `docs/superpowers/security/sonarqube.md` with this content:

```markdown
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

Bring up a local server (added to `docker-compose.yml`):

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
cd frontend && npm run test:coverage && cd ..
# scan (requires the sonar-scanner CLI or the docker scanner image)
docker run --rm --network=host \
  -e SONAR_HOST_URL=http://localhost:9000 \
  -e SONAR_TOKEN=<your-token> \
  -v "$PWD:/usr/src" sonarsource/sonar-scanner-cli
```

> Note: first SonarQube boot may require `sudo sysctl -w vm.max_map_count=262144` on Linux hosts.
```

- [ ] **Step 2: Commit**

```bash
git add docs/superpowers/security/sonarqube.md
git commit -m "docs: SonarQube secrets + local analysis instructions"
```

---

## Self-Review

- **Spec coverage:** backend coverage (Task 1), frontend coverage (Task 2), `sonar-project.properties` (Task 3), local compose server (Task 4), CI coverage upload (Task 5), gating `sonarqube` job (Task 6), docs/secrets (Task 7). All spec components covered.
- **Placeholders:** none — every step shows exact file content or commands with expected output. The one runtime-dependent value (`SONAR_TOKEN`/`SONAR_HOST_URL`) is intentionally externalized as secrets, documented in Task 7.
- **Consistency:** coverage report paths (`coverage.xml`, `frontend/coverage/lcov.info`) match across Task 1/2 (generation), Task 3 (`sonar-project.properties`), Task 5 (artifact upload), and Task 6 (download). `build.needs` set to `[test, security, sonarqube]` in Task 6 matches the spec's flow diagram. The `test` job currently has `needs`-free; `sonarqube` `needs: test` (string) is asserted exactly in Task 6 Step 3.
- **Verification realism:** the properties-file key count (10) matches the 10 `sonar.*` lines in Task 3 Step 1.
