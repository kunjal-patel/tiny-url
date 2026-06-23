# Terraform AWS Lambda Infrastructure Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Provision an alternative, **serverless** AWS deployment of the URL-shortener where the FastAPI app runs as a **Lambda container image** behind a **Lambda Function URL**, the React SPA is served from **S3 + CloudFront** (which also routes `/api/*`, `/health`, and short-code paths to the Lambda), the periodic click-flush runs as a **separate EventBridge-scheduled Lambda**, with managed **RDS PostgreSQL 16** and **ElastiCache Redis 7**, secrets in **SSM Parameter Store**, and Terraform remote state in S3 — then wire CI/CD to push the image to ECR and update both Lambda functions.

**Architecture:** This is a **parallel** Terraform root module under `infra-lambda/` (it does NOT modify the existing ECS module under `infra/`). The FastAPI app is wrapped with **Mangum** (an ASGI→Lambda adapter) and packaged as a Lambda **container image** reusing the existing [`Dockerfile`](../../../Dockerfile) base. Two Lambda functions share the same image but use different handlers: a **web** function (handler `app.lambda_web.handler`) fronted by a Function URL, and a **flush** function (handler `app.lambda_flush.handler`) triggered by an EventBridge rule every 1 minute. CloudFront is the single public entrypoint: it serves the React build from a private S3 bucket (OAC) for `/*`, and forwards `/api/*`, `/health`, and bare short-code paths to the Lambda Function URL via a custom origin. The Lambdas run **in the VPC** (private subnets) so they can reach RDS and ElastiCache over security-group rules; egress to AWS APIs goes through a NAT gateway. Runtime config (the four-key `.env` contract: `DATABASE_URL`, `REDIS_URL`, `BASE_URL`, `JWT_SECRET`, plus `ALEMBIC_DATABASE_URL`) is stored in SSM Parameter Store and read by a small bootstrap that exports them as environment variables — Lambda env vars are populated from SSM at deploy time via Terraform `data` lookups. Database migrations run as a **one-off invocation** of the flush image's `migrate` handler, not on every cold start.

**Tech Stack:** Terraform ≥ 1.7, AWS provider ~> 5.0, AWS (VPC, Lambda [container image], Lambda Function URL, ECR, CloudFront, S3, EventBridge Scheduler, RDS PostgreSQL 16, ElastiCache Redis 7, SSM Parameter Store, S3+DynamoDB state backend, IAM, CloudWatch Logs), Mangum, GitHub Actions with OIDC-assumed IAM role, Docker.

---

## Why this differs from the ECS plan

The companion plan [`2026-06-10-terraform-aws-infra.md`](2026-06-10-terraform-aws-infra.md) runs the same app on ECS Fargate. Lambda imposes constraints that plan did not have to solve, and this plan addresses each explicitly:

- **No long-running background loop.** [`app/main.py`](../../../app/main.py) starts an `asyncio` loop (`_click_flush_loop`) that calls `flush_clicks` every 5s. Lambda **freezes** the execution environment between invocations, so an in-process timer does not fire reliably. → The flush moves to a **dedicated EventBridge-scheduled Lambda** (Tasks 8, 11). The web app's `lifespan` must NOT start the loop under Lambda.
- **ASGI needs an adapter.** Lambda invokes a handler, not a uvicorn server. → **Mangum** wraps the FastAPI `app` (Task 2).
- **No nginx container.** The SPA is static; nginx's routing job (serve SPA, proxy `/api`, `/health`, and short codes to the app) moves to **CloudFront cache behaviors** (Task 13).
- **Cold-start migrations are wrong.** Running `alembic upgrade head` on every cold start (as the ECS task does on every start) would race across concurrent cold starts. → Migrations run as a **one-off `migrate` handler invocation** (Task 12).
- **Same `.env` contract.** The four keys from [`app/core/config.py`](../../../app/core/config.py) are unchanged; `JWT_SECRET` must not be the insecure default `dev-secret-change-me` (validated on the variable, matching `validate_security_config`).

---

## Prerequisites (one-time, performed by the operator — NOT Terraform)

Same backend bootstrap concept as the ECS plan, but with a **distinct state key** so the two deployments never collide:

- An S3 bucket for Terraform state (may reuse the ECS plan's bucket; this module uses key `url-shortener/lambda.tfstate`).
- A DynamoDB table for state locking (may reuse `url-shortener-tf-locks`).
- The GitHub OIDC identity provider in the account (account-global; created once — see Task 9 note).
- AWS credentials available locally with permission to create the resources in this plan.

Task 0 creates the bucket/table if they don't already exist (idempotent guard).

---

## File Structure

All Terraform for this serverless variant lives under `infra-lambda/` — a separate root module from `infra/`. Application glue (Mangum handlers) lives under `app/`. Terraform loads every `*.tf` in the directory as one module; file boundaries are organizational.

| File | Responsibility | Action |
|------|----------------|--------|
| `infra-lambda/bootstrap.sh` | Idempotent one-time creation of the S3 state bucket + DynamoDB lock table | **Create** |
| `infra-lambda/versions.tf` | Required Terraform & provider versions; S3 remote backend block (key `lambda.tfstate`) | **Create** |
| `infra-lambda/variables.tf` | All input variables (region, names, sizes, secrets, image tag) | **Create** |
| `infra-lambda/providers.tf` | AWS provider config (region, default tags); `us-east-1` aliased provider for CloudFront ACM (future TLS) | **Create** |
| `infra-lambda/network.tf` | VPC, public/private subnets, IGW, NAT, route tables | **Create** |
| `infra-lambda/security.tf` | Security groups: Lambda, RDS, Redis | **Create** |
| `infra-lambda/ecr.tf` | Single ECR repository for the app (Lambda container) image | **Create** |
| `infra-lambda/database.tf` | RDS PostgreSQL 16 instance + subnet group | **Create** |
| `infra-lambda/redis.tf` | ElastiCache Redis 7 replication group + subnet group | **Create** |
| `infra-lambda/secrets.tf` | SSM Parameter Store entries for the runtime config keys | **Create** |
| `infra-lambda/iam.tf` | Lambda execution role (VPC, logs, SSM read); GitHub OIDC deploy role | **Create** |
| `infra-lambda/lambda.tf` | Web Lambda (container), flush Lambda (container), Function URL, log groups | **Create** |
| `infra-lambda/schedule.tf` | EventBridge rule (rate 1 min) → flush Lambda + invoke permission | **Create** |
| `infra-lambda/frontend.tf` | S3 bucket for the SPA, CloudFront distribution + behaviors, OAC, bucket policy | **Create** |
| `infra-lambda/outputs.tf` | CloudFront domain, Function URL, ECR repo URL, Lambda names, deploy role ARN, S3 bucket | **Create** |
| `infra-lambda/terraform.tfvars.example` | Example values for all required variables (no real secrets) | **Create** |
| `infra-lambda/.gitignore` | Ignore `*.tfvars`, `.terraform/`, `*.tfstate*` | **Create** |
| `app/lambda_web.py` | Mangum handler wrapping the FastAPI app (background loop disabled) | **Create** |
| `app/lambda_flush.py` | `handler` (one flush tick) + `migrate` (alembic upgrade head) entrypoints | **Create** |
| `app/main.py` | Skip the background `_click_flush_loop` when running under Lambda | **Modify** |
| `Dockerfile.lambda` | Lambda-runtime image: AWS base image + app + Mangum, default CMD = web handler | **Create** |
| `pyproject.toml` | Add `mangum` to dependencies | **Modify** |
| `.github/workflows/ci-cd.yml` | Add a `build-lambda` + `deploy-lambda` path that pushes the Lambda image to ECR and updates both functions | **Modify** (or document as separate workflow) |
| `docs/INFRASTRUCTURE-LAMBDA.md` | How the serverless infra maps to the app, apply/destroy, required GitHub config | **Create** |

**Design note — one image, two handlers:** Both Lambdas use the *same* container image (built from `Dockerfile.lambda`) to keep the build single-shot. They differ only in the `image_config.command` Terraform sets per function: `["app.lambda_web.handler"]` vs `["app.lambda_flush.handler"]`. Migrations reuse the flush image with command `["app.lambda_flush.migrate"]` for a one-off invoke.

**Design note — CloudFront replaces nginx routing.** [`frontend/nginx.conf`](../../../frontend/nginx.conf) does four jobs: serve the SPA shell, proxy `/api/`, proxy `/health`, and proxy bare short codes (`/{code}`) to the app. CloudFront reproduces this with **ordered cache behaviors**: `/api/*`, `/health`, and a behavior for short-code paths point at the Lambda Function URL origin; the default `/*` behavior points at the S3 origin with a custom error response mapping 403/404 → `/index.html` (SPA fallback). See Task 13 for the exact behavior precedence.

**Design note — short-code routing on CloudFront.** Short codes are bare single-segment paths like `/SUdEmnk` with no prefix, which collide with SPA routes (`/login`, `/dashboard`). CloudFront path patterns can't express "single segment that isn't a known SPA route." The plan resolves this the same way nginx's `try_files $uri @backend` did: the **default behavior is S3**, and for any path S3 returns 403/404 (i.e. not a real static asset and not a defined SPA route file), CloudFront's custom error response serves the SPA. The SPA's client router then recognizes a short code is not one of its routes and issues a client-side `GET /api/...`? **No** — to preserve server-side 302 redirects, this plan routes short codes through the Lambda by giving the SPA explicit, known routes (`/`, `/login`, `/register`, `/dashboard`) their own S3 behavior, and making the **default** behavior the **Lambda origin** (which serves the 302 redirect for short codes and returns the app's 404 otherwise). Static assets live under `/assets/*` (its own S3 behavior). This is the exact precedence encoded in Task 13.

---

### Task 0: Bootstrap the Terraform remote-state backend (idempotent)

Create (or confirm) the S3 bucket and DynamoDB lock table that hold this module's state. Safe to run even if the ECS plan already created them.

**Files:**
- Create: `infra-lambda/bootstrap.sh`

- [ ] **Step 1: Create `infra-lambda/bootstrap.sh`**

```bash
#!/usr/bin/env bash
# One-time, idempotent creation of the Terraform remote-state backend (S3 + DynamoDB).
# Safe to re-run and safe if the ECS plan already created these (it reuses them).
# Usage: AWS_REGION=ap-south-1 STATE_BUCKET=my-tf-state-bucket ./infra-lambda/bootstrap.sh
set -euo pipefail

: "${AWS_REGION:?set AWS_REGION}"
: "${STATE_BUCKET:?set STATE_BUCKET (must be globally unique)}"
LOCK_TABLE="${LOCK_TABLE:-url-shortener-tf-locks}"

if aws s3api head-bucket --bucket "${STATE_BUCKET}" 2>/dev/null; then
  echo "State bucket ${STATE_BUCKET} already exists; reusing."
else
  echo "Creating state bucket: ${STATE_BUCKET} in ${AWS_REGION}"
  if [ "${AWS_REGION}" = "us-east-1" ]; then
    aws s3api create-bucket --bucket "${STATE_BUCKET}" --region "${AWS_REGION}"
  else
    aws s3api create-bucket --bucket "${STATE_BUCKET}" --region "${AWS_REGION}" \
      --create-bucket-configuration "LocationConstraint=${AWS_REGION}"
  fi
  aws s3api put-bucket-versioning --bucket "${STATE_BUCKET}" \
    --versioning-configuration Status=Enabled
  aws s3api put-public-access-block --bucket "${STATE_BUCKET}" \
    --public-access-block-configuration \
    BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
fi

if aws dynamodb describe-table --table-name "${LOCK_TABLE}" --region "${AWS_REGION}" >/dev/null 2>&1; then
  echo "Lock table ${LOCK_TABLE} already exists; reusing."
else
  echo "Creating lock table: ${LOCK_TABLE}"
  aws dynamodb create-table \
    --table-name "${LOCK_TABLE}" \
    --attribute-definitions AttributeName=LockID,AttributeType=S \
    --key-schema AttributeName=LockID,KeyType=HASH \
    --billing-mode PAY_PER_REQUEST \
    --region "${AWS_REGION}" >/dev/null
fi

echo "OK: backend ready. Bucket=${STATE_BUCKET} Table=${LOCK_TABLE}"
echo "Put the bucket/region into infra-lambda/versions.tf backend block, then 'terraform init'."
```

- [ ] **Step 2: Make it executable**

Run: `chmod +x infra-lambda/bootstrap.sh`

- [ ] **Step 3: Verify the script parses (no execution)**

Run: `bash -n infra-lambda/bootstrap.sh && echo OK`
Expected: prints `OK` (syntax check only; creates nothing).

- [ ] **Step 4: Commit**

```bash
git add infra-lambda/bootstrap.sh
git commit -m "infra: add idempotent Terraform state bootstrap for lambda module"
```

---

### Task 1: Add Mangum dependency

The web Lambda needs Mangum to adapt the ASGI app to the Lambda event/handler model.

**Files:**
- Modify: `pyproject.toml`

- [ ] **Step 1: Add `mangum` to `pyproject.toml` dependencies**

In [`pyproject.toml`](../../../pyproject.toml), find the `dependencies = [` list and add the `mangum` line after `"email-validator>=2.1",`:

```toml
  "email-validator>=2.1",
  "mangum>=0.17",
```

- [ ] **Step 2: Verify it installs into the dev venv**

Run: `.venv/bin/pip install -e . && .venv/bin/python -c "import mangum; print(mangum.__version__)"`
Expected: prints a version `>= 0.17` with no resolution errors. (If there is no `.venv`, create it first: `python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev]"`.)

- [ ] **Step 3: Commit**

```bash
git add pyproject.toml
git commit -m "feat: add mangum dependency for Lambda ASGI adapter"
```

---

### Task 2: Web Lambda handler (Mangum) + disable the background loop under Lambda

`app.lambda_web.handler` wraps the FastAPI app with Mangum. Because the app's `lifespan` starts the `_click_flush_loop` (which can't run under Lambda's freeze model), `main.py` must skip that loop when an env var signals Lambda. TDD: write a test asserting the handler returns a 200 for `/health` and that the loop is skipped when `RUN_BACKGROUND_FLUSH=0`.

**Files:**
- Create: `app/lambda_web.py`
- Modify: `app/main.py`
- Test: `tests/test_lambda_web.py`

- [ ] **Step 1: Write the failing test**

Create `tests/test_lambda_web.py`:

```python
import os
import importlib


def test_health_through_mangum_handler():
    """The Mangum-wrapped handler returns 200 for GET /health via an API-Gateway-v2 event."""
    os.environ["RUN_BACKGROUND_FLUSH"] = "0"  # don't start the asyncio loop under test
    lambda_web = importlib.import_module("app.lambda_web")

    event = {
        "version": "2.0",
        "routeKey": "$default",
        "rawPath": "/health",
        "rawQueryString": "",
        "headers": {"host": "example.com"},
        "requestContext": {
            "http": {"method": "GET", "path": "/health", "sourceIp": "1.2.3.4"},
        },
        "isBase64Encoded": False,
    }
    resp = lambda_web.handler(event, None)
    assert resp["statusCode"] == 200
    assert "ok" in resp["body"]


def test_background_loop_skipped_when_disabled():
    """main.run_background_flush() is False when RUN_BACKGROUND_FLUSH=0."""
    os.environ["RUN_BACKGROUND_FLUSH"] = "0"
    main = importlib.reload(importlib.import_module("app.main"))
    assert main.run_background_flush() is False
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_lambda_web.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.lambda_web'` (and `AttributeError: ... 'run_background_flush'`).

- [ ] **Step 3: Add the loop guard to `app/main.py`**

In [`app/main.py`](../../../app/main.py), add an `os` import at the top and a `run_background_flush()` helper, then gate the loop in `lifespan`. Replace the `lifespan` function:

```python
@asynccontextmanager
async def lifespan(app: FastAPI):
    validate_security_config(get_settings())
    task = None
    if run_background_flush():
        task = asyncio.create_task(_click_flush_loop())
    try:
        yield
    finally:
        if task is not None:
            task.cancel()
```

Add near the top of the file (after the existing imports):

```python
import os


def run_background_flush() -> bool:
    """Whether to run the in-process periodic flush loop.

    Disabled under Lambda (RUN_BACKGROUND_FLUSH=0) because Lambda freezes the
    execution environment between invocations; the flush runs as a separate
    EventBridge-scheduled function instead. Defaults to enabled for uvicorn/ECS.
    """
    return os.getenv("RUN_BACKGROUND_FLUSH", "1") != "0"
```

- [ ] **Step 4: Create `app/lambda_web.py`**

```python
"""AWS Lambda entrypoint for the FastAPI web app (Mangum ASGI adapter).

Used by the `web` Lambda function. The in-process click-flush loop is disabled
here (see app.main.run_background_flush); flushing runs as a separate scheduled
Lambda (app.lambda_flush).
"""
import os

# Ensure the background loop never starts inside the request Lambda.
os.environ.setdefault("RUN_BACKGROUND_FLUSH", "0")

from mangum import Mangum
from app.main import app

# api_gateway_base_path="/" because CloudFront forwards the full path unchanged.
handler = Mangum(app, lifespan="on")
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `.venv/bin/pytest tests/test_lambda_web.py -v`
Expected: PASS (2 passed). The `/health` route returns 200 through Mangum; the loop guard returns `False`.

- [ ] **Step 6: Confirm the existing suite still passes (loop default unchanged for uvicorn)**

Run: `.venv/bin/pytest tests/test_lambda_web.py -q && .venv/bin/python -c "import os; os.environ.pop('RUN_BACKGROUND_FLUSH', None); import importlib, app.main as m; importlib.reload(m); print(m.run_background_flush())"`
Expected: tests pass, then prints `True` — with the env var unset (uvicorn/ECS), the loop still runs by default.

- [ ] **Step 7: Commit**

```bash
git add app/lambda_web.py app/main.py tests/test_lambda_web.py
git commit -m "feat: Mangum web Lambda handler; gate background flush loop under Lambda"
```

---

### Task 3: Flush + migrate Lambda handlers

`app.lambda_flush` exposes two synchronous Lambda entrypoints that bridge into the existing async code with `asyncio.run`: `handler` runs one `flush_clicks` tick (the work the asyncio loop used to do every 5s), and `migrate` runs `alembic upgrade head`. Both are pure functions of their globals, so they test cleanly with the real signatures from [`app/services/click_service.py`](../../../app/services/click_service.py) (`flush_clicks(redis, session) -> int`) and [`app/db/postgres/session.py`](../../../app/db/postgres/session.py) (`SessionLocal`).

**Files:**
- Create: `app/lambda_flush.py`
- Test: `tests/test_lambda_flush.py`

- [ ] **Step 1: Write the failing test**

Create `tests/test_lambda_flush.py`:

```python
import importlib
from unittest.mock import patch


def test_flush_handler_runs_one_flush_and_returns_count():
    """handler() runs a single flush tick and returns {'flushed': <int>}."""
    lambda_flush = importlib.import_module("app.lambda_flush")

    async def fake_flush_once():
        return 7

    with patch.object(lambda_flush, "_flush_once", fake_flush_once):
        result = lambda_flush.handler({}, None)

    assert result == {"flushed": 7}


def test_migrate_invokes_alembic_upgrade_head():
    """migrate() shells out to `alembic upgrade head` exactly once."""
    lambda_flush = importlib.import_module("app.lambda_flush")

    with patch.object(lambda_flush.subprocess, "run") as run:
        run.return_value.returncode = 0
        result = lambda_flush.migrate({}, None)

    run.assert_called_once()
    args = run.call_args[0][0]
    assert args[:3] == ["alembic", "upgrade", "head"]
    assert result == {"migrated": True}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_lambda_flush.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.lambda_flush'`.

- [ ] **Step 3: Create `app/lambda_flush.py`**

```python
"""AWS Lambda entrypoints for periodic click-flush and DB migrations.

- handler: invoked by EventBridge on a schedule; runs one flush_clicks tick.
- migrate: invoked once (manually / by CI) to apply alembic migrations.

Both bridge the app's async code into Lambda's sync handler via asyncio.run.
"""
import asyncio
import subprocess

from app.db.redis.client import redis_client
from app.db.postgres.session import SessionLocal
from app.services.click_service import flush_clicks


async def _flush_once() -> int:
    async with SessionLocal() as session:
        return await flush_clicks(redis_client, session)


def handler(event, context):
    """EventBridge-triggered: flush buffered clicks from Redis to Postgres once."""
    flushed = asyncio.run(_flush_once())
    return {"flushed": flushed}


def migrate(event, context):
    """One-off: apply database migrations. ALEMBIC_DATABASE_URL is set from SSM env."""
    result = subprocess.run(
        ["alembic", "upgrade", "head"],
        check=True,
        capture_output=True,
        text=True,
    )
    return {"migrated": result.returncode == 0}
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv/bin/pytest tests/test_lambda_flush.py -v`
Expected: PASS (2 passed).

- [ ] **Step 5: Commit**

```bash
git add app/lambda_flush.py tests/test_lambda_flush.py
git commit -m "feat: flush + migrate Lambda handlers bridging async app code"
```

---

### Task 4: Lambda container image (`Dockerfile.lambda`)

A Lambda-runtime image using the AWS Python base image. It installs the app (and its native deps `asyncpg`/`psycopg2-binary`, which build cleanly in this base) and sets the default handler to the web function. Per-function commands are overridden by Terraform.

**Files:**
- Create: `Dockerfile.lambda`

- [ ] **Step 1: Create `Dockerfile.lambda`**

```dockerfile
# Lambda container image for the FastAPI app (web + flush + migrate handlers).
# The AWS base image ships the Lambda Runtime Interface Client; CMD is the handler.
FROM public.ecr.aws/lambda/python:3.12

# LAMBDA_TASK_ROOT is the working dir the runtime imports handlers from.
COPY pyproject.toml ${LAMBDA_TASK_ROOT}/
COPY app ${LAMBDA_TASK_ROOT}/app
COPY migrations ${LAMBDA_TASK_ROOT}/migrations
COPY alembic.ini ${LAMBDA_TASK_ROOT}/

# Install into the system site-packages the runtime sees (no editable install in Lambda).
RUN pip install --no-cache-dir . && pip install --no-cache-dir mangum>=0.17

# Default handler = web app. The flush/migrate functions override CMD via Terraform.
CMD ["app.lambda_web.handler"]
```

- [ ] **Step 2: Build the image locally to confirm it assembles**

Run: `docker build -f Dockerfile.lambda -t url-shortener-lambda:check .`
Expected: build succeeds; final line `naming to ... url-shortener-lambda:check done`.

- [ ] **Step 3: Confirm all three handlers import inside the image**

Run:
```bash
docker run --rm --entrypoint python url-shortener-lambda:check -c \
  "import app.lambda_web, app.lambda_flush; print('handlers OK')"
```
Expected: prints `handlers OK` (imports resolve; Mangum + app load).

- [ ] **Step 4: Commit**

```bash
git add Dockerfile.lambda
git commit -m "feat: Lambda container image for web/flush/migrate handlers"
```

---

### Task 5: Terraform versions + remote backend

Pin Terraform and the AWS provider; declare the S3 backend with a **lambda-specific key** so it never collides with the ECS state.

**Files:**
- Create: `infra-lambda/versions.tf`

- [ ] **Step 1: Create `infra-lambda/versions.tf`**

```hcl
terraform {
  required_version = ">= 1.7.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }

  # Backend values are intentionally hardcoded (Terraform forbids variables here).
  # Replace bucket/region with what infra-lambda/bootstrap.sh created, then:
  #   terraform init
  # NOTE the key differs from the ECS module so the two states never collide.
  backend "s3" {
    bucket         = "REPLACE_WITH_STATE_BUCKET"
    key            = "url-shortener/lambda.tfstate"
    region         = "REPLACE_WITH_AWS_REGION"
    dynamodb_table = "url-shortener-tf-locks"
    encrypt        = true
  }
}
```

- [ ] **Step 2: Verify formatting**

Run: `cd infra-lambda && terraform fmt -check versions.tf; cd ..`
Expected: no output, exit 0.

- [ ] **Step 3: Commit**

```bash
git add infra-lambda/versions.tf
git commit -m "infra: pin terraform/aws provider and declare s3 backend (lambda key)"
```

---

### Task 6: Input variables

Declare every input. Secrets (`jwt_secret`, `db_password`) are `sensitive`; `jwt_secret` rejects the insecure default and short strings.

**Files:**
- Create: `infra-lambda/variables.tf`

- [ ] **Step 1: Create `infra-lambda/variables.tf`**

```hcl
variable "aws_region" {
  description = "AWS region to deploy into"
  type        = string
  default     = "ap-south-1"
}

variable "project_name" {
  description = "Name prefix for all resources"
  type        = string
  default     = "url-shortener-lambda"
}

variable "vpc_cidr" {
  description = "CIDR block for the VPC"
  type        = string
  default     = "10.30.0.0/16"
}

variable "az_count" {
  description = "Number of Availability Zones to span (>=2 for RDS)"
  type        = number
  default     = 2
}

variable "image_tag" {
  description = "Image tag (git SHA) for the Lambda container image in ECR"
  type        = string
  default     = "latest"
}

variable "lambda_memory" {
  description = "Memory (MiB) for the web Lambda; CPU scales with memory"
  type        = number
  default     = 1024
}

variable "lambda_timeout" {
  description = "Web Lambda timeout (seconds)"
  type        = number
  default     = 30
}

variable "flush_timeout" {
  description = "Flush Lambda timeout (seconds)"
  type        = number
  default     = 60
}

variable "db_instance_class" {
  description = "RDS instance class"
  type        = string
  default     = "db.t4g.micro"
}

variable "db_name" {
  description = "Initial database name"
  type        = string
  default     = "urlshortener"
}

variable "db_username" {
  description = "RDS master username"
  type        = string
  default     = "appuser"
}

variable "db_password" {
  description = "RDS master password"
  type        = string
  sensitive   = true
}

variable "redis_node_type" {
  description = "ElastiCache node type"
  type        = string
  default     = "cache.t4g.micro"
}

variable "base_url" {
  description = "Public base URL for short links (the CloudFront domain or a custom domain)."
  type        = string
}

variable "jwt_secret" {
  description = "JWT signing secret (long random string)"
  type        = string
  sensitive   = true

  validation {
    condition     = var.jwt_secret != "dev-secret-change-me" && length(var.jwt_secret) >= 16
    error_message = "jwt_secret must not be the insecure dev default and must be at least 16 characters."
  }
}

variable "github_repo" {
  description = "GitHub repo in 'owner/name' form, used to scope the OIDC deploy role"
  type        = string
}
```

- [ ] **Step 2: Verify formatting**

Run: `cd infra-lambda && terraform fmt -check variables.tf; cd ..`
Expected: no output, exit 0.

- [ ] **Step 3: Commit**

```bash
git add infra-lambda/variables.tf
git commit -m "infra: declare input variables with sensitive + jwt validation (lambda)"
```

---

### Task 7: Provider configuration

Configure the AWS provider with default tags. Add a second provider aliased to `us-east-1` — CloudFront ACM certificates must live there (used later if a custom domain/TLS is added; harmless to declare now).

**Files:**
- Create: `infra-lambda/providers.tf`

- [ ] **Step 1: Create `infra-lambda/providers.tf`**

```hcl
provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project   = var.project_name
      ManagedBy = "terraform"
      Variant   = "lambda"
    }
  }
}

# CloudFront ACM certs must be in us-east-1. Declared for future custom-domain TLS.
provider "aws" {
  alias  = "us_east_1"
  region = "us-east-1"

  default_tags {
    tags = {
      Project   = var.project_name
      ManagedBy = "terraform"
      Variant   = "lambda"
    }
  }
}

data "aws_availability_zones" "available" {
  state = "available"
}
```

- [ ] **Step 2: Verify formatting**

Run: `cd infra-lambda && terraform fmt -check providers.tf; cd ..`
Expected: no output, exit 0.

- [ ] **Step 3: Commit**

```bash
git add infra-lambda/providers.tf
git commit -m "infra: aws provider + us-east-1 alias for cloudfront (lambda)"
```

---

### Task 8: Networking (VPC, subnets, NAT)

Same topology as the ECS plan, distinct CIDR. Lambdas run in the **private** subnets; they reach AWS APIs (SSM, ECR, CloudWatch) and the internet through the NAT gateway in the public subnet.

**Files:**
- Create: `infra-lambda/network.tf`

- [ ] **Step 1: Create `infra-lambda/network.tf`**

```hcl
locals {
  azs = slice(data.aws_availability_zones.available.names, 0, var.az_count)
}

resource "aws_vpc" "main" {
  cidr_block           = var.vpc_cidr
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = { Name = "${var.project_name}-vpc" }
}

resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id
  tags   = { Name = "${var.project_name}-igw" }
}

resource "aws_subnet" "public" {
  count                   = var.az_count
  vpc_id                  = aws_vpc.main.id
  cidr_block              = cidrsubnet(var.vpc_cidr, 8, count.index)
  availability_zone       = local.azs[count.index]
  map_public_ip_on_launch = true

  tags = { Name = "${var.project_name}-public-${count.index}" }
}

resource "aws_subnet" "private" {
  count             = var.az_count
  vpc_id            = aws_vpc.main.id
  cidr_block        = cidrsubnet(var.vpc_cidr, 8, count.index + var.az_count)
  availability_zone = local.azs[count.index]

  tags = { Name = "${var.project_name}-private-${count.index}" }
}

resource "aws_eip" "nat" {
  domain = "vpc"
  tags   = { Name = "${var.project_name}-nat-eip" }
}

resource "aws_nat_gateway" "main" {
  allocation_id = aws_eip.nat.id
  subnet_id     = aws_subnet.public[0].id
  depends_on    = [aws_internet_gateway.main]

  tags = { Name = "${var.project_name}-nat" }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main.id
  }

  tags = { Name = "${var.project_name}-public-rt" }
}

resource "aws_route_table_association" "public" {
  count          = var.az_count
  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}

resource "aws_route_table" "private" {
  vpc_id = aws_vpc.main.id

  route {
    cidr_block     = "0.0.0.0/0"
    nat_gateway_id = aws_nat_gateway.main.id
  }

  tags = { Name = "${var.project_name}-private-rt" }
}

resource "aws_route_table_association" "private" {
  count          = var.az_count
  subnet_id      = aws_subnet.private[count.index].id
  route_table_id = aws_route_table.private.id
}
```

- [ ] **Step 2: Verify formatting**

Run: `cd infra-lambda && terraform fmt -check network.tf; cd ..`
Expected: no output, exit 0.

- [ ] **Step 3: Commit**

```bash
git add infra-lambda/network.tf
git commit -m "infra: VPC, subnets, IGW, NAT, routes (lambda)"
```

---

### Task 9: Security groups

Three SGs: the Lambda SG (egress only — Lambdas initiate connections to RDS/Redis), RDS allows 5432 from the Lambda SG, Redis allows 6379 from the Lambda SG.

**Files:**
- Create: `infra-lambda/security.tf`

- [ ] **Step 1: Create `infra-lambda/security.tf`**

```hcl
resource "aws_security_group" "lambda" {
  name        = "${var.project_name}-lambda-sg"
  description = "Lambda ENIs: egress to RDS/Redis/AWS APIs"
  vpc_id      = aws_vpc.main.id

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = { Name = "${var.project_name}-lambda-sg" }
}

resource "aws_security_group" "rds" {
  name        = "${var.project_name}-rds-sg"
  description = "Postgres 5432 from Lambda only"
  vpc_id      = aws_vpc.main.id

  ingress {
    description     = "Postgres from Lambda"
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.lambda.id]
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = { Name = "${var.project_name}-rds-sg" }
}

resource "aws_security_group" "redis" {
  name        = "${var.project_name}-redis-sg"
  description = "Redis 6379 from Lambda only"
  vpc_id      = aws_vpc.main.id

  ingress {
    description     = "Redis from Lambda"
    from_port       = 6379
    to_port         = 6379
    protocol        = "tcp"
    security_groups = [aws_security_group.lambda.id]
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = { Name = "${var.project_name}-redis-sg" }
}
```

- [ ] **Step 2: Verify formatting**

Run: `cd infra-lambda && terraform fmt -check security.tf; cd ..`
Expected: no output, exit 0.

- [ ] **Step 3: Commit**

```bash
git add infra-lambda/security.tf
git commit -m "infra: security groups for lambda/rds/redis"
```

---

### Task 10: ECR repository

One private ECR repo for the Lambda container image, with scan-on-push and an untagged-expiry lifecycle policy.

**Files:**
- Create: `infra-lambda/ecr.tf`

- [ ] **Step 1: Create `infra-lambda/ecr.tf`**

```hcl
resource "aws_ecr_repository" "app" {
  name                 = "${var.project_name}-app"
  image_tag_mutability = "MUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }

  tags = { Name = "${var.project_name}-app" }
}

resource "aws_ecr_lifecycle_policy" "app" {
  repository = aws_ecr_repository.app.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Expire untagged images older than 14 days"
      selection = {
        tagStatus   = "untagged"
        countType   = "sinceImagePushed"
        countUnit   = "days"
        countNumber = 14
      }
      action = { type = "expire" }
    }]
  })
}
```

- [ ] **Step 2: Verify formatting**

Run: `cd infra-lambda && terraform fmt -check ecr.tf; cd ..`
Expected: no output, exit 0.

- [ ] **Step 3: Commit**

```bash
git add infra-lambda/ecr.tf
git commit -m "infra: ECR repo for the lambda container image"
```

---

### Task 11: RDS PostgreSQL 16

Identical to the ECS plan, reachable only from the Lambda SG.

**Files:**
- Create: `infra-lambda/database.tf`

- [ ] **Step 1: Create `infra-lambda/database.tf`**

```hcl
resource "aws_db_subnet_group" "main" {
  name       = "${var.project_name}-db-subnets"
  subnet_ids = aws_subnet.private[*].id

  tags = { Name = "${var.project_name}-db-subnets" }
}

resource "aws_db_instance" "main" {
  identifier     = "${var.project_name}-db"
  engine         = "postgres"
  engine_version = "16"
  instance_class = var.db_instance_class

  allocated_storage     = 20
  max_allocated_storage = 100
  storage_type          = "gp3"
  storage_encrypted     = true

  db_name  = var.db_name
  username = var.db_username
  password = var.db_password

  db_subnet_group_name   = aws_db_subnet_group.main.name
  vpc_security_group_ids = [aws_security_group.rds.id]
  publicly_accessible    = false

  multi_az                = false
  backup_retention_period = 7
  skip_final_snapshot     = true
  deletion_protection     = false

  tags = { Name = "${var.project_name}-db" }
}
```

- [ ] **Step 2: Verify formatting**

Run: `cd infra-lambda && terraform fmt -check database.tf; cd ..`
Expected: no output, exit 0.

- [ ] **Step 3: Commit**

```bash
git add infra-lambda/database.tf
git commit -m "infra: RDS PostgreSQL 16 in private subnets (lambda)"
```

---

### Task 12: ElastiCache Redis 7

Single-node Redis 7, reachable only from the Lambda SG.

**Files:**
- Create: `infra-lambda/redis.tf`

- [ ] **Step 1: Create `infra-lambda/redis.tf`**

```hcl
resource "aws_elasticache_subnet_group" "main" {
  name       = "${var.project_name}-redis-subnets"
  subnet_ids = aws_subnet.private[*].id
}

resource "aws_elasticache_replication_group" "main" {
  replication_group_id = "${var.project_name}-redis"
  description          = "Redis 7 for ${var.project_name}"

  engine         = "redis"
  engine_version = "7.1"
  node_type      = var.redis_node_type
  port           = 6379

  num_cache_clusters = 1

  subnet_group_name  = aws_elasticache_subnet_group.main.name
  security_group_ids = [aws_security_group.redis.id]

  automatic_failover_enabled = false
  at_rest_encryption_enabled = true

  tags = { Name = "${var.project_name}-redis" }
}
```

- [ ] **Step 2: Verify formatting**

Run: `cd infra-lambda && terraform fmt -check redis.tf; cd ..`
Expected: no output, exit 0.

- [ ] **Step 3: Commit**

```bash
git add infra-lambda/redis.tf
git commit -m "infra: ElastiCache Redis 7 single node (lambda)"
```

---

### Task 13: SSM Parameter Store secrets (the `.env` contract)

Store the runtime config keys as SSM parameters, assembled from the RDS/Redis attributes. Lambda env vars are populated from these in Task 15. `DATABASE_URL` uses the async driver (matches [`app/db/postgres/session.py`](../../../app/db/postgres/session.py)); `ALEMBIC_DATABASE_URL` uses the sync driver (matches [`migrations/env.py`](../../../migrations/env.py), which reads `ALEMBIC_DATABASE_URL`). `ENVIRONMENT=production` is set so `validate_security_config` enforces non-default secrets.

**Files:**
- Create: `infra-lambda/secrets.tf`

- [ ] **Step 1: Create `infra-lambda/secrets.tf`**

```hcl
locals {
  database_url         = "postgresql+asyncpg://${var.db_username}:${var.db_password}@${aws_db_instance.main.address}:5432/${var.db_name}"
  alembic_database_url = "postgresql+psycopg2://${var.db_username}:${var.db_password}@${aws_db_instance.main.address}:5432/${var.db_name}"
  redis_url            = "redis://${aws_elasticache_replication_group.main.primary_endpoint_address}:6379/0"
}

resource "aws_ssm_parameter" "database_url" {
  name  = "/${var.project_name}/DATABASE_URL"
  type  = "SecureString"
  value = local.database_url
}

resource "aws_ssm_parameter" "alembic_database_url" {
  name  = "/${var.project_name}/ALEMBIC_DATABASE_URL"
  type  = "SecureString"
  value = local.alembic_database_url
}

resource "aws_ssm_parameter" "redis_url" {
  name  = "/${var.project_name}/REDIS_URL"
  type  = "SecureString"
  value = local.redis_url
}

resource "aws_ssm_parameter" "base_url" {
  name  = "/${var.project_name}/BASE_URL"
  type  = "String"
  value = var.base_url
}

resource "aws_ssm_parameter" "jwt_secret" {
  name  = "/${var.project_name}/JWT_SECRET"
  type  = "SecureString"
  value = var.jwt_secret
}
```

- [ ] **Step 2: Verify formatting**

Run: `cd infra-lambda && terraform fmt -check secrets.tf; cd ..`
Expected: no output, exit 0.

- [ ] **Step 3: Commit**

```bash
git add infra-lambda/secrets.tf
git commit -m "infra: SSM parameters for the .env contract (lambda)"
```

---

### Task 14: IAM roles (Lambda execution, GitHub OIDC deploy)

Two roles:
1. **Lambda execution role** — the managed `AWSLambdaVPCAccessExecutionRole` (ENI + logs) plus an inline policy to read the five SSM parameters.
2. **GitHub OIDC deploy role** — push to ECR and update both Lambda functions.

**Files:**
- Create: `infra-lambda/iam.tf`

- [ ] **Step 1: Create `infra-lambda/iam.tf`**

```hcl
data "aws_caller_identity" "current" {}

# ---------- Lambda execution role ----------
data "aws_iam_policy_document" "lambda_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "lambda_exec" {
  name               = "${var.project_name}-lambda-exec"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

# VPC access (ENIs) + CloudWatch Logs.
resource "aws_iam_role_policy_attachment" "lambda_vpc" {
  role       = aws_iam_role.lambda_exec.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaVPCAccessExecutionRole"
}

# Read the SSM parameters used to populate env vars (decrypt for SecureString).
data "aws_iam_policy_document" "ssm_read" {
  statement {
    actions = ["ssm:GetParameters", "ssm:GetParameter"]
    resources = [
      aws_ssm_parameter.database_url.arn,
      aws_ssm_parameter.alembic_database_url.arn,
      aws_ssm_parameter.redis_url.arn,
      aws_ssm_parameter.base_url.arn,
      aws_ssm_parameter.jwt_secret.arn,
    ]
  }
  statement {
    actions   = ["kms:Decrypt"]
    resources = ["*"]
    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["ssm.${var.aws_region}.amazonaws.com"]
    }
  }
}

resource "aws_iam_role_policy" "lambda_ssm" {
  name   = "${var.project_name}-ssm-read"
  role   = aws_iam_role.lambda_exec.id
  policy = data.aws_iam_policy_document.ssm_read.json
}

# ---------- GitHub OIDC deploy role ----------
data "aws_iam_openid_connect_provider" "github" {
  url = "https://token.actions.githubusercontent.com"
}

data "aws_iam_policy_document" "github_assume" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [data.aws_iam_openid_connect_provider.github.arn]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }
    condition {
      test     = "StringLike"
      variable = "token.actions.githubusercontent.com:sub"
      values   = ["repo:${var.github_repo}:ref:refs/heads/main"]
    }
  }
}

resource "aws_iam_role" "github_deploy" {
  name               = "${var.project_name}-github-deploy"
  assume_role_policy = data.aws_iam_policy_document.github_assume.json
}

data "aws_iam_policy_document" "github_deploy" {
  statement {
    actions = [
      "ecr:GetAuthorizationToken",
      "ecr:BatchCheckLayerAvailability",
      "ecr:CompleteLayerUpload",
      "ecr:InitiateLayerUpload",
      "ecr:PutImage",
      "ecr:UploadLayerPart",
      "ecr:BatchGetImage",
    ]
    resources = ["*"]
  }

  # Update both functions to the freshly pushed image + invoke migrate.
  statement {
    actions = [
      "lambda:UpdateFunctionCode",
      "lambda:GetFunction",
      "lambda:InvokeFunction",
    ]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "github_deploy" {
  name   = "${var.project_name}-github-deploy"
  role   = aws_iam_role.github_deploy.id
  policy = data.aws_iam_policy_document.github_deploy.json
}
```

- [ ] **Step 2: Verify formatting**

Run: `cd infra-lambda && terraform fmt -check iam.tf; cd ..`
Expected: no output, exit 0.

**Note (documented, not a code step):** This assumes the GitHub OIDC provider already exists in the account (`data "aws_iam_openid_connect_provider" "github"`). It is account-global. If both this and the ECS module run in the same account, they **share** the one provider. If it does not exist, the operator creates it once:
`aws iam create-open-id-connect-provider --url https://token.actions.githubusercontent.com --client-id-list sts.amazonaws.com`

- [ ] **Step 3: Commit**

```bash
git add infra-lambda/iam.tf
git commit -m "infra: lambda execution role + github oidc deploy role"
```

---

### Task 15: Lambda functions + Function URL + log groups

The web and flush Lambdas share one image (`package_type = "Image"`), differ only by `image_config.command`. Both run in the VPC. Env vars are populated from the SSM parameter *values* via `data` lookups so the app reads them with no SSM round-trip at runtime. The web Lambda gets a public **Function URL** (CloudFront is the real front door; the URL is the CloudFront origin).

**Files:**
- Create: `infra-lambda/lambda.tf`

- [ ] **Step 1: Create `infra-lambda/lambda.tf`**

```hcl
locals {
  image_uri = "${aws_ecr_repository.app.repository_url}:${var.image_tag}"

  # Env vars injected into every function. SSM holds the source of truth; we read
  # the resolved values here so the app gets plain env vars (config.py reads these).
  common_env = {
    ENVIRONMENT          = "production"
    RUN_BACKGROUND_FLUSH = "0" # never run the in-process loop under Lambda
    DATABASE_URL         = aws_ssm_parameter.database_url.value
    ALEMBIC_DATABASE_URL = aws_ssm_parameter.alembic_database_url.value
    REDIS_URL            = aws_ssm_parameter.redis_url.value
    BASE_URL             = aws_ssm_parameter.base_url.value
    JWT_SECRET           = aws_ssm_parameter.jwt_secret.value
  }
}

resource "aws_cloudwatch_log_group" "web" {
  name              = "/aws/lambda/${var.project_name}-web"
  retention_in_days = 14
}

resource "aws_cloudwatch_log_group" "flush" {
  name              = "/aws/lambda/${var.project_name}-flush"
  retention_in_days = 14
}

resource "aws_lambda_function" "web" {
  function_name = "${var.project_name}-web"
  role          = aws_iam_role.lambda_exec.arn
  package_type  = "Image"
  image_uri     = local.image_uri
  memory_size   = var.lambda_memory
  timeout       = var.lambda_timeout

  image_config {
    command = ["app.lambda_web.handler"]
  }

  vpc_config {
    subnet_ids         = aws_subnet.private[*].id
    security_group_ids = [aws_security_group.lambda.id]
  }

  environment {
    variables = local.common_env
  }

  depends_on = [aws_cloudwatch_log_group.web]

  # CI updates the image via update-function-code; ignore tag drift so TF doesn't fight CI.
  lifecycle {
    ignore_changes = [image_uri]
  }
}

resource "aws_lambda_function" "flush" {
  function_name = "${var.project_name}-flush"
  role          = aws_iam_role.lambda_exec.arn
  package_type  = "Image"
  image_uri     = local.image_uri
  memory_size   = 512
  timeout       = var.flush_timeout

  image_config {
    command = ["app.lambda_flush.handler"]
  }

  vpc_config {
    subnet_ids         = aws_subnet.private[*].id
    security_group_ids = [aws_security_group.lambda.id]
  }

  environment {
    variables = local.common_env
  }

  depends_on = [aws_cloudwatch_log_group.flush]

  lifecycle {
    ignore_changes = [image_uri]
  }
}

# Public Function URL for the web Lambda; CloudFront uses this as a custom origin.
# AuthType NONE because CloudFront is the gate (no IAM signing from the CDN edge).
resource "aws_lambda_function_url" "web" {
  function_name      = aws_lambda_function.web.function_name
  authorization_type = "NONE"
}
```

- [ ] **Step 2: Verify formatting**

Run: `cd infra-lambda && terraform fmt -check lambda.tf; cd ..`
Expected: no output, exit 0.

- [ ] **Step 3: Commit**

```bash
git add infra-lambda/lambda.tf
git commit -m "infra: web + flush Lambdas (container), function URL, log groups"
```

---

### Task 16: EventBridge schedule → flush Lambda

A `rate(1 minute)` EventBridge rule invokes the flush Lambda, replacing the deleted in-process 5s loop. (1 minute is EventBridge's finest `rate`; acceptable for click aggregation. For sub-minute flushing, EventBridge Scheduler with a cron-like schedule or a self-re-invoking step function would be needed — out of scope for the POC; noted in the doc.)

**Files:**
- Create: `infra-lambda/schedule.tf`

- [ ] **Step 1: Create `infra-lambda/schedule.tf`**

```hcl
resource "aws_cloudwatch_event_rule" "flush" {
  name                = "${var.project_name}-flush-schedule"
  description         = "Periodic click-flush (replaces the in-process asyncio loop)"
  schedule_expression = "rate(1 minute)"
}

resource "aws_cloudwatch_event_target" "flush" {
  rule      = aws_cloudwatch_event_rule.flush.name
  target_id = "flush-lambda"
  arn       = aws_lambda_function.flush.arn
}

resource "aws_lambda_permission" "allow_eventbridge" {
  statement_id  = "AllowExecutionFromEventBridge"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.flush.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.flush.arn
}
```

- [ ] **Step 2: Verify formatting**

Run: `cd infra-lambda && terraform fmt -check schedule.tf; cd ..`
Expected: no output, exit 0.

- [ ] **Step 3: Commit**

```bash
git add infra-lambda/schedule.tf
git commit -m "infra: EventBridge rate(1 min) rule invoking the flush Lambda"
```

---

### Task 17: Frontend — S3 bucket + CloudFront (replaces nginx)

A private S3 bucket holds the React build; CloudFront serves it with an Origin Access Control (OAC). CloudFront's ordered behaviors reproduce nginx's routing (see the design note). The **default** behavior is the Lambda Function URL origin (so bare short codes get a server-side 302); explicit S3 behaviors handle `/assets/*` and the known SPA route files.

**Files:**
- Create: `infra-lambda/frontend.tf`

- [ ] **Step 1: Create `infra-lambda/frontend.tf`**

```hcl
# ---------- S3 bucket for the SPA build ----------
resource "aws_s3_bucket" "spa" {
  bucket = "${var.project_name}-spa-${data.aws_caller_identity.current.account_id}"
}

resource "aws_s3_bucket_public_access_block" "spa" {
  bucket                  = aws_s3_bucket.spa.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# ---------- CloudFront origin access + origins ----------
resource "aws_cloudfront_origin_access_control" "spa" {
  name                              = "${var.project_name}-spa-oac"
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

# The Lambda Function URL host (strip the scheme for CloudFront's domain_name).
locals {
  function_url_host = replace(replace(aws_lambda_function_url.web.function_url, "https://", ""), "/", "")
}

resource "aws_cloudfront_distribution" "main" {
  enabled             = true
  default_root_object = "index.html"
  comment             = "${var.project_name} CDN (SPA on S3 + API/redirects on Lambda)"

  # --- S3 origin (SPA static files) ---
  origin {
    origin_id                = "s3-spa"
    domain_name              = aws_s3_bucket.spa.bucket_regional_domain_name
    origin_access_control_id = aws_cloudfront_origin_access_control.spa.id
  }

  # --- Lambda Function URL origin (API, health, short-code redirects) ---
  origin {
    origin_id   = "lambda-web"
    domain_name = local.function_url_host

    custom_origin_config {
      http_port              = 80
      https_port             = 443
      origin_protocol_policy = "https-only"
      origin_ssl_protocols   = ["TLSv1.2"]
    }
  }

  # Default behavior -> Lambda. Bare short codes (e.g. /SUdEmnk) hit this and get a 302.
  default_cache_behavior {
    target_origin_id       = "lambda-web"
    viewer_protocol_policy = "redirect-to-https"
    allowed_methods        = ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"]
    cached_methods         = ["GET", "HEAD"]

    # Forward everything; the app needs Host/Authorization and must not be cached.
    forwarded_values {
      query_string = true
      headers      = ["Authorization", "Host", "Content-Type"]
      cookies {
        forward = "all"
      }
    }
    min_ttl     = 0
    default_ttl = 0
    max_ttl     = 0
  }

  # API calls -> Lambda.
  ordered_cache_behavior {
    path_pattern           = "/api/*"
    target_origin_id       = "lambda-web"
    viewer_protocol_policy = "redirect-to-https"
    allowed_methods        = ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"]
    cached_methods         = ["GET", "HEAD"]
    forwarded_values {
      query_string = true
      headers      = ["Authorization", "Host", "Content-Type"]
      cookies {
        forward = "all"
      }
    }
    min_ttl     = 0
    default_ttl = 0
    max_ttl     = 0
  }

  # Health check -> Lambda.
  ordered_cache_behavior {
    path_pattern           = "/health"
    target_origin_id       = "lambda-web"
    viewer_protocol_policy = "redirect-to-https"
    allowed_methods        = ["GET", "HEAD", "OPTIONS"]
    cached_methods         = ["GET", "HEAD"]
    forwarded_values {
      query_string = false
      headers      = ["Host"]
      cookies {
        forward = "none"
      }
    }
    min_ttl     = 0
    default_ttl = 0
    max_ttl     = 0
  }

  # Hashed static assets -> S3 (cacheable).
  ordered_cache_behavior {
    path_pattern           = "/assets/*"
    target_origin_id       = "s3-spa"
    viewer_protocol_policy = "redirect-to-https"
    allowed_methods        = ["GET", "HEAD"]
    cached_methods         = ["GET", "HEAD"]
    forwarded_values {
      query_string = false
      cookies {
        forward = "none"
      }
    }
    min_ttl     = 0
    default_ttl = 86400
    max_ttl     = 31536000
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  viewer_certificate {
    cloudfront_default_certificate = true
  }

  price_class = "PriceClass_100"
}

# ---------- S3 bucket policy: allow only this CloudFront distribution (OAC) ----------
data "aws_iam_policy_document" "spa_bucket" {
  statement {
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.spa.arn}/*"]
    principals {
      type        = "Service"
      identifiers = ["cloudfront.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "AWS:SourceArn"
      values   = [aws_cloudfront_distribution.main.arn]
    }
  }
}

resource "aws_s3_bucket_policy" "spa" {
  bucket = aws_s3_bucket.spa.id
  policy = data.aws_iam_policy_document.spa_bucket.json
}
```

**Routing note (SPA shell for `/login`, `/dashboard`, etc.):** The known SPA routes are served by the React app's client-side router *after* `index.html` loads. Because the default behavior is the Lambda origin, requests to `/login` etc. would hit the app, not S3. To serve the SPA shell for those known routes, the React build is configured (Task 19) to use **hash routing** OR the deploy step (Task 20) uploads `index.html` to those exact S3 keys and adds per-route S3 behaviors. The simplest, lowest-risk choice for this POC — encoded in Task 19 — is **hash-based routing** (`/#/login`), so every non-API, non-short-code page load is just `/` served from S3 via the default→Lambda path returning the app's catch-all… which is wrong. **Decision:** add explicit S3 behaviors for the known SPA routes below, and let the SPA use normal (history) routing. Append these `ordered_cache_behavior` blocks **before** the `/assets/*` block:

```hcl
  # Known SPA routes -> S3 index.html (uploaded to these keys in Task 20).
  ordered_cache_behavior {
    path_pattern           = "/login"
    target_origin_id       = "s3-spa"
    viewer_protocol_policy = "redirect-to-https"
    allowed_methods        = ["GET", "HEAD"]
    cached_methods         = ["GET", "HEAD"]
    forwarded_values {
      query_string = false
      cookies {
        forward = "none"
      }
    }
    min_ttl     = 0
    default_ttl = 0
    max_ttl     = 300
  }

  ordered_cache_behavior {
    path_pattern           = "/register"
    target_origin_id       = "s3-spa"
    viewer_protocol_policy = "redirect-to-https"
    allowed_methods        = ["GET", "HEAD"]
    cached_methods         = ["GET", "HEAD"]
    forwarded_values {
      query_string = false
      cookies {
        forward = "none"
      }
    }
    min_ttl     = 0
    default_ttl = 0
    max_ttl     = 300
  }

  ordered_cache_behavior {
    path_pattern           = "/dashboard"
    target_origin_id       = "s3-spa"
    viewer_protocol_policy = "redirect-to-https"
    allowed_methods        = ["GET", "HEAD"]
    cached_methods         = ["GET", "HEAD"]
    forwarded_values {
      query_string = false
      cookies {
        forward = "none"
      }
    }
    min_ttl     = 0
    default_ttl = 0
    max_ttl     = 300
  }
```

And add a CloudFront custom error response so S3 misses on those keys still serve the shell — append inside the distribution resource:

```hcl
  custom_error_response {
    error_code            = 403
    response_code         = 200
    response_page_path    = "/index.html"
    error_caching_min_ttl = 0
  }

  custom_error_response {
    error_code            = 404
    response_code         = 200
    response_page_path    = "/index.html"
    error_caching_min_ttl = 0
  }
```

> Note: the custom error response only fires for the **S3** origin's 403/404 (the SPA behaviors and `/assets/*`). The default→Lambda behavior is unaffected, so short codes still get the app's real 302/404. The `/` root request is served from S3 via `default_root_object = "index.html"` only when it hits an S3 behavior; since `/` matches the default (Lambda) behavior, add one more S3 behavior for the exact root:

```hcl
  ordered_cache_behavior {
    path_pattern           = "/index.html"
    target_origin_id       = "s3-spa"
    viewer_protocol_policy = "redirect-to-https"
    allowed_methods        = ["GET", "HEAD"]
    cached_methods         = ["GET", "HEAD"]
    forwarded_values {
      query_string = false
      cookies {
        forward = "none"
      }
    }
    min_ttl     = 0
    default_ttl = 0
    max_ttl     = 300
  }
```

The SPA entry is reached at `/index.html` (the deploy step prints this URL); the bare `/` path is intentionally the Lambda app (which serves a redirect/landing or 404). This keeps short-code routing server-side and unambiguous. The doc (Task 21) states the canonical app URL is `https://<cloudfront-domain>/index.html`.

- [ ] **Step 2: Verify formatting**

Run: `cd infra-lambda && terraform fmt -check frontend.tf; cd ..`
Expected: no output, exit 0.

- [ ] **Step 3: Commit**

```bash
git add infra-lambda/frontend.tf
git commit -m "infra: S3 + CloudFront for SPA, behaviors reproduce nginx routing"
```

---

### Task 18: Outputs + tfvars example + .gitignore

Expose what operators and CI need.

**Files:**
- Create: `infra-lambda/outputs.tf`
- Create: `infra-lambda/terraform.tfvars.example`
- Create: `infra-lambda/.gitignore`

- [ ] **Step 1: Create `infra-lambda/outputs.tf`**

```hcl
output "cloudfront_domain_name" {
  description = "Public CloudFront domain (app entry: https://<domain>/index.html)"
  value       = aws_cloudfront_distribution.main.domain_name
}

output "lambda_function_url" {
  description = "Web Lambda Function URL (CloudFront origin; not the public entry)"
  value       = aws_lambda_function_url.web.function_url
}

output "ecr_repository_url" {
  description = "ECR repo URL for the Lambda container image"
  value       = aws_ecr_repository.app.repository_url
}

output "web_lambda_name" {
  description = "Web Lambda function name (CI updates its code)"
  value       = aws_lambda_function.web.function_name
}

output "flush_lambda_name" {
  description = "Flush Lambda function name (CI updates its code)"
  value       = aws_lambda_function.flush.function_name
}

output "spa_bucket_name" {
  description = "S3 bucket the SPA build is uploaded to"
  value       = aws_s3_bucket.spa.id
}

output "github_deploy_role_arn" {
  description = "IAM role ARN that GitHub Actions assumes via OIDC"
  value       = aws_iam_role.github_deploy.arn
}

output "rds_endpoint" {
  description = "RDS endpoint host"
  value       = aws_db_instance.main.address
}

output "redis_endpoint" {
  description = "Redis primary endpoint host"
  value       = aws_elasticache_replication_group.main.primary_endpoint_address
}
```

- [ ] **Step 2: Create `infra-lambda/terraform.tfvars.example`**

```hcl
aws_region   = "ap-south-1"
project_name = "url-shortener-lambda"

# Secrets — copy to terraform.tfvars (gitignored) and fill with real values.
db_password = "REPLACE_WITH_STRONG_DB_PASSWORD"
jwt_secret  = "REPLACE_WITH_LONG_RANDOM_STRING_AT_LEAST_16_CHARS"

# Public base URL for short links. Use the CloudFront domain after first apply.
base_url = "https://REPLACE_WITH_CLOUDFRONT_DOMAIN"

# Used to scope the GitHub OIDC deploy role to this repo's main branch.
github_repo = "REPLACE_WITH_OWNER/REPO"

# Image tag defaults to "latest"; CI passes git SHAs.
# image_tag = "latest"
```

- [ ] **Step 3: Create `infra-lambda/.gitignore`**

```gitignore
# Never commit real variable values, local state, or provider plugins.
*.tfvars
!*.tfvars.example
.terraform/
.terraform.lock.hcl
*.tfstate
*.tfstate.*
crash.log
```

- [ ] **Step 4: Verify formatting**

Run: `cd infra-lambda && terraform fmt -check outputs.tf terraform.tfvars.example; cd ..`
Expected: no output, exit 0.

- [ ] **Step 5: Commit**

```bash
git add infra-lambda/outputs.tf infra-lambda/terraform.tfvars.example infra-lambda/.gitignore
git commit -m "infra: outputs, tfvars example, gitignore (lambda)"
```

---

### Task 19: First Terraform apply (manual, operator-run)

Initialize against the real backend, plan, and apply. This touches real AWS and costs money; operator-run, not automated.

**Files:**
- None (operations only)

- [ ] **Step 1: Bootstrap the backend (once; idempotent)**

Run:
```bash
AWS_REGION=ap-south-1 STATE_BUCKET=<your-unique-bucket> ./infra-lambda/bootstrap.sh
```
Expected: ends with `OK: backend ready.` Then edit `infra-lambda/versions.tf`, replacing `REPLACE_WITH_STATE_BUCKET` and `REPLACE_WITH_AWS_REGION`. Commit:
```bash
git add infra-lambda/versions.tf && git commit -m "infra: set real s3 backend bucket/region (lambda)"
```

- [ ] **Step 2: Ensure the GitHub OIDC provider exists (once per account)**

Run: `aws iam list-open-id-connect-providers | grep -q token.actions.githubusercontent.com && echo EXISTS || echo MISSING`
If `MISSING`:
```bash
aws iam create-open-id-connect-provider \
  --url https://token.actions.githubusercontent.com \
  --client-id-list sts.amazonaws.com
```
Expected after creation: re-running prints `EXISTS`.

- [ ] **Step 3: Build and push an initial image to ECR (the Lambda needs an image to create)**

Lambda container functions cannot be created against a non-existent image tag. So unlike the ECS plan, you must push the image **before** the first apply. First create just the ECR repo:
```bash
cd infra-lambda
terraform init
terraform apply -target=aws_ecr_repository.app -auto-approve
ECR_URL=$(terraform output -raw ecr_repository_url 2>/dev/null || aws ecr describe-repositories --repository-names url-shortener-lambda-app --query 'repositories[0].repositoryUri' --output text)
cd ..
aws ecr get-login-password --region ap-south-1 | docker login --username AWS --password-stdin "${ECR_URL%/*}"
docker build -f Dockerfile.lambda -t "${ECR_URL}:latest" .
docker push "${ECR_URL}:latest"
```
Expected: `docker push` completes; `latest` exists in the repo.

- [ ] **Step 4: Create your real tfvars**

Run: `cp infra-lambda/terraform.tfvars.example infra-lambda/terraform.tfvars`
Then edit it: fill `db_password`, `jwt_secret` (≥16 chars, not the dev default), `base_url` (placeholder `https://pending` for now), `github_repo`. This file is gitignored.

- [ ] **Step 5: Validate the full config**

Run: `cd infra-lambda && terraform validate`
Expected: `Success! The configuration is valid.`

- [ ] **Step 6: Plan**

Run: `cd infra-lambda && terraform plan -out=tfplan`
Expected: a plan adding ~35 resources (VPC, subnets, SGs, ECR [already created], RDS, Redis, SSM x5, 2 Lambdas + Function URL + 2 log groups, EventBridge rule/target/permission, S3 + CloudFront + OAC + bucket policy, IAM roles). No errors.

- [ ] **Step 7: Apply**

Run: `cd infra-lambda && terraform apply tfplan`
Expected: `Apply complete!` with outputs including `cloudfront_domain_name`, `lambda_function_url`, `ecr_repository_url`, `web_lambda_name`, `flush_lambda_name`, `spa_bucket_name`, `github_deploy_role_arn`.

- [ ] **Step 8: Run migrations once via the migrate handler**

Run:
```bash
aws lambda invoke \
  --function-name url-shortener-lambda-flush \
  --cli-binary-format raw-in-base64-out \
  --payload '{}' \
  --invocation-type RequestResponse \
  --qualifier '$LATEST' \
  /tmp/migrate-out.json
# Override the command for a one-off migrate by publishing a temporary alias is overkill;
# instead invoke the dedicated migrate by temporarily updating the flush function's command:
```
Because both functions default their command via Terraform, the cleanest one-off migration is a temporary command override on the flush function:
```bash
aws lambda update-function-configuration \
  --function-name url-shortener-lambda-flush \
  --image-config '{"Command":["app.lambda_flush.migrate"]}'
aws lambda wait function-updated --function-name url-shortener-lambda-flush
aws lambda invoke --function-name url-shortener-lambda-flush --payload '{}' \
  --cli-binary-format raw-in-base64-out /tmp/migrate-out.json
cat /tmp/migrate-out.json   # expect {"migrated": true}
# restore the flush command:
aws lambda update-function-configuration \
  --function-name url-shortener-lambda-flush \
  --image-config '{"Command":["app.lambda_flush.handler"]}'
aws lambda wait function-updated --function-name url-shortener-lambda-flush
```
Expected: `/tmp/migrate-out.json` contains `{"migrated": true}`; tables are created in RDS.

- [ ] **Step 9: Set `base_url` to the CloudFront domain and re-apply**

Edit `infra-lambda/terraform.tfvars`, set `base_url = "https://<cloudfront_domain_name>"`, then:
Run: `cd infra-lambda && terraform apply -auto-approve`
Expected: the `BASE_URL` SSM parameter and both Lambdas' `BASE_URL` env var change.

- [ ] **Step 10: Record the outputs for CI**

Run: `cd infra-lambda && terraform output`
Expected: copy `github_deploy_role_arn`, `ecr_repository_url`, `web_lambda_name`, `flush_lambda_name`, `spa_bucket_name`, `cloudfront_domain_name`, `aws_region` — these become GitHub repo variables in Task 20.

---

### Task 20: Build the SPA and upload to S3

The React build must point at the CloudFront-relative API base (`/api`) so it works behind the CDN. Build it and sync to the SPA bucket. This is operator/CI work; the manual version is here, and Task 21 wires it into CI.

**Files:**
- None (operations only; uses the existing `frontend/` build)

- [ ] **Step 1: Build the frontend with a relative API base**

The frontend already calls the API via relative paths through nginx in the compose/ECS setup, so no env change is needed — same-origin `/api` works behind CloudFront too. Build:
```bash
cd frontend && npm ci && npm run build && cd ..
```
Expected: a `frontend/dist/` directory containing `index.html` and `assets/`.

- [ ] **Step 2: Upload the build to S3**

Run:
```bash
SPA_BUCKET=$(cd infra-lambda && terraform output -raw spa_bucket_name)
aws s3 sync frontend/dist/ "s3://${SPA_BUCKET}/" --delete
```
Expected: `index.html` and `assets/*` uploaded.

- [ ] **Step 3: Invalidate the CloudFront cache**

Run:
```bash
DIST_ID=$(aws cloudfront list-distributions \
  --query "DistributionList.Items[?Comment=='url-shortener-lambda CDN (SPA on S3 + API/redirects on Lambda)'].Id | [0]" \
  --output text)
aws cloudfront create-invalidation --distribution-id "$DIST_ID" --paths "/*"
```
Expected: an invalidation is created (`Status: InProgress`).

- [ ] **Step 4: Verify the SPA loads and the API works through CloudFront**

Run:
```bash
CF=$(cd infra-lambda && terraform output -raw cloudfront_domain_name)
curl -fsS "https://${CF}/health"
curl -fsSI "https://${CF}/index.html" | head -1
```
Expected: `/health` returns `{"status":"ok"}` (Lambda path); `/index.html` returns `HTTP/2 200` (S3 path).

---

### Task 21: Wire CI/CD — push the Lambda image, update functions, deploy SPA

Add a serverless deploy path to the pipeline. It authenticates via OIDC, pushes the Lambda image to ECR, updates both functions' code, runs migrations, and syncs the SPA to S3. This is **additive** — it does not remove the ECS jobs; gate it so only one runs (here, gated behind a workflow input / separate file). The simplest approach: a separate workflow file `lambda-deploy.yml` triggered manually or on `main`.

**Files:**
- Modify (or Create): `.github/workflows/lambda-deploy.yml`

**GitHub config required first (operator, repo Settings → Variables):** `AWS_REGION`, `AWS_LAMBDA_DEPLOY_ROLE_ARN` (= `github_deploy_role_arn`), `ECR_LAMBDA_REPO` (= `ecr_repository_url`), `WEB_LAMBDA_NAME` (= `web_lambda_name`), `FLUSH_LAMBDA_NAME` (= `flush_lambda_name`), `SPA_BUCKET` (= `spa_bucket_name`), `CLOUDFRONT_DOMAIN` (= `cloudfront_domain_name`). No long-lived keys — OIDC.

- [ ] **Step 1: Create `.github/workflows/lambda-deploy.yml`**

```yaml
name: lambda-deploy

on:
  workflow_dispatch: {}

permissions:
  id-token: write
  contents: read

jobs:
  deploy-lambda:
    runs-on: ubuntu-latest
    environment: production
    steps:
      - uses: actions/checkout@v4

      - name: Configure AWS credentials (OIDC)
        uses: aws-actions/configure-aws-credentials@v4
        with:
          role-to-assume: ${{ vars.AWS_LAMBDA_DEPLOY_ROLE_ARN }}
          aws-region: ${{ vars.AWS_REGION }}

      - name: Log in to Amazon ECR
        uses: aws-actions/amazon-ecr-login@v2

      - name: Build and push the Lambda image
        run: |
          docker build -f Dockerfile.lambda \
            -t "${{ vars.ECR_LAMBDA_REPO }}:${{ github.sha }}" \
            -t "${{ vars.ECR_LAMBDA_REPO }}:latest" .
          docker push "${{ vars.ECR_LAMBDA_REPO }}:${{ github.sha }}"
          docker push "${{ vars.ECR_LAMBDA_REPO }}:latest"

      - name: Update web Lambda to the new image
        run: |
          aws lambda update-function-code \
            --function-name "${{ vars.WEB_LAMBDA_NAME }}" \
            --image-uri "${{ vars.ECR_LAMBDA_REPO }}:${{ github.sha }}"
          aws lambda wait function-updated --function-name "${{ vars.WEB_LAMBDA_NAME }}"

      - name: Update flush Lambda to the new image
        run: |
          aws lambda update-function-code \
            --function-name "${{ vars.FLUSH_LAMBDA_NAME }}" \
            --image-uri "${{ vars.ECR_LAMBDA_REPO }}:${{ github.sha }}"
          aws lambda wait function-updated --function-name "${{ vars.FLUSH_LAMBDA_NAME }}"

      - name: Run database migrations (temporary command override on flush)
        run: |
          aws lambda update-function-configuration \
            --function-name "${{ vars.FLUSH_LAMBDA_NAME }}" \
            --image-config '{"Command":["app.lambda_flush.migrate"]}'
          aws lambda wait function-updated --function-name "${{ vars.FLUSH_LAMBDA_NAME }}"
          aws lambda invoke --function-name "${{ vars.FLUSH_LAMBDA_NAME }}" \
            --payload '{}' --cli-binary-format raw-in-base64-out /tmp/migrate.json
          cat /tmp/migrate.json
          aws lambda update-function-configuration \
            --function-name "${{ vars.FLUSH_LAMBDA_NAME }}" \
            --image-config '{"Command":["app.lambda_flush.handler"]}'
          aws lambda wait function-updated --function-name "${{ vars.FLUSH_LAMBDA_NAME }}"

      - name: Build and deploy the SPA
        run: |
          cd frontend && npm ci && npm run build && cd ..
          aws s3 sync frontend/dist/ "s3://${{ vars.SPA_BUCKET }}/" --delete

      - name: Invalidate CloudFront
        run: |
          DIST_ID=$(aws cloudfront list-distributions \
            --query "DistributionList.Items[?contains(Comment, 'url-shortener-lambda')].Id | [0]" \
            --output text)
          aws cloudfront create-invalidation --distribution-id "$DIST_ID" --paths "/*"
```

- [ ] **Step 2: Validate the YAML parses**

Run: `python3.12 -c "import yaml; yaml.safe_load(open('.github/workflows/lambda-deploy.yml'))" && echo OK`
Expected: prints `OK`. (If `python3.12` lacks PyYAML, use `.venv/bin/python`.)

- [ ] **Step 3: Commit**

```bash
git add .github/workflows/lambda-deploy.yml
git commit -m "ci: serverless deploy workflow (push image, update lambdas, deploy SPA)"
```

---

### Task 22: End-to-end verification (operator-run)

Confirm the serverless deployment serves the app and short codes redirect server-side.

**Files:**
- None (operations only)

- [ ] **Step 1: Confirm both Lambdas are Active**

Run:
```bash
for f in url-shortener-lambda-web url-shortener-lambda-flush; do
  aws lambda get-function --function-name "$f" \
    --query 'Configuration.{name:FunctionName,state:State,lastUpdate:LastUpdateStatus}'
done
```
Expected: `state: Active`, `lastUpdate: Successful` for both.

- [ ] **Step 2: Confirm the schedule is enabled**

Run: `aws events describe-rule --name url-shortener-lambda-flush-schedule --query '{state:State,sched:ScheduleExpression}'`
Expected: `state: ENABLED`, `sched: rate(1 minute)`.

- [ ] **Step 3: Hit health through CloudFront**

Run: `curl -fsS "https://$(cd infra-lambda && terraform output -raw cloudfront_domain_name)/health"`
Expected: `{"status":"ok"}` — proves CloudFront → Function URL → Lambda → app.

- [ ] **Step 4: Smoke-test shortening + server-side redirect**

Run:
```bash
CF=$(cd infra-lambda && terraform output -raw cloudfront_domain_name)
CODE=$(curl -fsS -X POST "https://${CF}/api/shorten" \
  -H 'Content-Type: application/json' \
  -d '{"url":"https://example.com"}' | python3 -c "import sys,json;d=json.load(sys.stdin);print(d.get('short_url',d).rsplit('/',1)[-1] if isinstance(d,dict) else d)")
curl -fsSI "https://${CF}/${CODE}" | head -1
```
Expected: the POST returns a short code whose `short_url` host is the CloudFront domain (the `BASE_URL`); fetching `/{code}` returns `HTTP/2 302` (server-side redirect via the default→Lambda behavior).

- [ ] **Step 5: Confirm the scheduled flush ran**

Run:
```bash
aws logs tail /aws/lambda/url-shortener-lambda-flush --since 3m --format short
```
Expected: at least one invocation log line within the last ~3 minutes showing a `{"flushed": <n>}`-style return (clicks from Step 4 are flushed to RDS by the scheduled Lambda).

---

### Task 23: Document the serverless infrastructure

Write `docs/INFRASTRUCTURE-LAMBDA.md` so an engineer can apply, deploy, and tear down without reading every `.tf`.

**Files:**
- Create: `docs/INFRASTRUCTURE-LAMBDA.md`

- [ ] **Step 1: Create the doc**

````markdown
# Infrastructure (AWS, Terraform) — Serverless / Lambda variant

A **serverless** deployment of the URL-shortener, provisioned by Terraform under
[`infra-lambda/`](../infra-lambda). This is an alternative to the ECS Fargate deployment
([`infra/`](../infra) + [`docs/INFRASTRUCTURE.md`](INFRASTRUCTURE.md)); the two use
**separate Terraform state** (`url-shortener/lambda.tfstate` vs `url-shortener/terraform.tfstate`)
and can run side by side or independently.

## Topology

```
Internet
  → CloudFront
      ├ /api/*, /health, /{shortcode}, /  → Lambda Function URL → web Lambda (FastAPI + Mangum)
      └ /index.html, /login, /register,
        /dashboard, /assets/*             → S3 (React SPA build)

web Lambda  (in VPC, private subnets) ─┬─ RDS PostgreSQL 16 (private)
flush Lambda (EventBridge rate 1 min) ─┴─ ElastiCache Redis 7 (private)
```

Both Lambdas share **one container image** (`Dockerfile.lambda`), differing only by handler
command: `app.lambda_web.handler` (web) and `app.lambda_flush.handler` (flush). The
**in-process click-flush loop is disabled under Lambda** (`RUN_BACKGROUND_FLUSH=0`); the flush
runs as a separate EventBridge-scheduled Lambda every minute. Migrations run as a one-off
`app.lambda_flush.migrate` invocation, not on cold start.

Runtime config (`DATABASE_URL`, `REDIS_URL`, `BASE_URL`, `JWT_SECRET`, `ALEMBIC_DATABASE_URL`)
lives in SSM Parameter Store and is injected into both functions as environment variables.

**Canonical app URL:** `https://<cloudfront_domain_name>/index.html` (the SPA entry).
Short links use the CloudFront domain as `BASE_URL` and redirect server-side via the web Lambda.

## One-time bootstrap

1. State backend (idempotent; may reuse the ECS bucket):
   `AWS_REGION=<region> STATE_BUCKET=<unique> ./infra-lambda/bootstrap.sh`
   then set bucket/region in [`infra-lambda/versions.tf`](../infra-lambda/versions.tf).
2. GitHub OIDC provider (account-global, shared with the ECS module if present):
   `aws iam create-open-id-connect-provider --url https://token.actions.githubusercontent.com --client-id-list sts.amazonaws.com`

## Apply

Lambda **container** functions need an image present before creation, so push first:

```bash
cd infra-lambda && terraform init
terraform apply -target=aws_ecr_repository.app -auto-approve     # create ECR repo
ECR=$(terraform output -raw ecr_repository_url); cd ..
aws ecr get-login-password --region <region> | docker login --username AWS --password-stdin "${ECR%/*}"
docker build -f Dockerfile.lambda -t "${ECR}:latest" . && docker push "${ECR}:latest"

cp infra-lambda/terraform.tfvars.example infra-lambda/terraform.tfvars   # fill secrets
cd infra-lambda && terraform apply
```

Then run migrations once and set `base_url` to the CloudFront domain (see the plan, Task 19,
Steps 8–9). Required tfvars: `db_password`, `jwt_secret` (≥16 chars, not `dev-secret-change-me`),
`base_url`, `github_repo`.

## Deploy (CI)

GitHub Actions ([`.github/workflows/lambda-deploy.yml`](../.github/workflows/lambda-deploy.yml),
`workflow_dispatch`): pushes the image to ECR via OIDC → `update-function-code` on both Lambdas →
runs migrations (temporary `migrate` command override) → builds + syncs the SPA to S3 →
invalidates CloudFront.

Set these **repo Variables** (no long-lived keys — OIDC): `AWS_REGION`,
`AWS_LAMBDA_DEPLOY_ROLE_ARN`, `ECR_LAMBDA_REPO`, `WEB_LAMBDA_NAME`, `FLUSH_LAMBDA_NAME`,
`SPA_BUCKET`, `CLOUDFRONT_DOMAIN` — all from `terraform output`.

## Click flush cadence

EventBridge `rate(1 minute)` is the finest fixed rate. The compose/ECS deployment flushes every
5s in-process; the serverless deployment flushes every 60s. Buffered clicks live in Redis between
flushes, so no clicks are lost — only the RDS write is delayed up to a minute.

## Tear down

```bash
cd infra-lambda && terraform destroy
```
Empty the SPA bucket first if `destroy` complains it is non-empty:
`aws s3 rm s3://<spa_bucket_name> --recursive`. The state backend (S3 + DynamoDB) is **not**
destroyed by this (shared, created by `bootstrap.sh`). `skip_final_snapshot` and
`deletion_protection = false` mean RDS is destroyed without a final snapshot — fine for a POC.

## Cost note

Lambda + CloudFront + S3 are near-zero at idle (pay-per-request). The always-on costs are the
**NAT gateway**, **RDS** (`db.t4g.micro`), and **ElastiCache** (`cache.t4g.micro`). Removing the
NAT (using VPC endpoints for SSM/ECR/CloudWatch instead) would cut idle cost further — noted as a
future optimization.
````

- [ ] **Step 2: Verify the referenced files exist**

Run: `for f in infra-lambda/versions.tf infra-lambda/terraform.tfvars.example Dockerfile.lambda app/lambda_web.py app/lambda_flush.py .github/workflows/lambda-deploy.yml; do test -f "$f" && echo "OK $f" || echo "MISSING $f"; done`
Expected: `OK` for every file.

- [ ] **Step 3: Commit**

```bash
git add docs/INFRASTRUCTURE-LAMBDA.md
git commit -m "docs: document the serverless (Lambda) AWS infrastructure"
```

---

## Self-Review

**Spec coverage** (request: "one more terraform plan where use lambda functions" — i.e. the same app on AWS using Lambda):
- Lambda as the compute → Task 15 (web + flush container Lambdas), Task 2 (Mangum handler). ✓
- Terraform-provisioned, parallel to ECS, separate state → Tasks 5, 18 (distinct backend key, `infra-lambda/`). ✓
- The background flush loop problem under Lambda → Tasks 2, 3, 16 (gate the loop; EventBridge-scheduled flush Lambda). ✓
- Public entrypoint replacing nginx → Task 17 (CloudFront behaviors reproducing nginx routing) + S3 SPA. ✓
- Managed Postgres / Redis → Tasks 11, 12. ✓
- The `.env` contract in SSM, injected into Lambdas → Tasks 13, 15. ✓
- Image registry the Lambda pulls from (ECR) → Task 10; image build → Task 4. ✓
- Migrations without cold-start races → Tasks 3, 19 (one-off `migrate` handler). ✓
- Least-privilege networking + IAM incl. keyless CI → Tasks 8, 9, 14. ✓
- Wire CI to push image + update functions + deploy SPA → Task 21; verified end-to-end → Task 22. ✓
- Apply + teardown + docs → Tasks 19, 20, 23. ✓

**Placeholder scan:** No "TBD"/"add error handling"/"write tests for the above". The only `REPLACE_WITH_*` tokens are operator-filled (state bucket, region, secrets, repo) with exact steps (Tasks 5, 19) telling the operator what to enter. Every `.tf`/YAML/Python/Dockerfile step contains complete content.

**Type/name consistency:**
- `var.project_name` (default `url-shortener-lambda`) drives every resource name; function names `${project_name}-web`/`${project_name}-flush` are referenced identically in `outputs.tf` (Task 18), the EventBridge target (Task 16), CI (Task 21), and verification (Task 22). ✓
- Handler command strings `app.lambda_web.handler`, `app.lambda_flush.handler`, `app.lambda_flush.migrate` are identical across the Python modules (Tasks 2, 3), the Dockerfile default CMD (Task 4), the Terraform `image_config.command` (Task 15), and the migrate override (Tasks 19, 21). ✓
- The five SSM parameters (`database_url`, `alembic_database_url`, `redis_url`, `base_url`, `jwt_secret`) declared in Task 13 are referenced by the same names in the IAM read policy (Task 14) and the Lambda `common_env` (Task 15). ✓
- `flush_clicks(redis, session) -> int` and `SessionLocal` used in `app/lambda_flush.py` (Task 3) match the real signatures in [`app/services/click_service.py`](../../../app/services/click_service.py) and [`app/db/postgres/session.py`](../../../app/db/postgres/session.py). ✓
- `RUN_BACKGROUND_FLUSH` is set/read consistently: written by `app/lambda_web.py` (Task 2), gated in `app/main.py` via `run_background_flush()` (Task 2), and set in Lambda `common_env` (Task 15). ✓
- `ALEMBIC_DATABASE_URL` (read by [`migrations/env.py`](../../../migrations/env.py)) is assembled in Task 13 and injected in Task 15; `migrate` handler (Task 3) shells `alembic upgrade head` which picks it up. ✓
- `JWT_SECRET` insecure default `dev-secret-change-me` rejected by the `jwt_secret` variable validation (Task 6), matching `validate_security_config` in `app/core/config.py`; `ENVIRONMENT=production` (Task 15) activates that check. ✓
- CloudFront origin id `lambda-web` / `s3-spa` used consistently across the default behavior, ordered behaviors, and origins (Task 17). ✓
````
