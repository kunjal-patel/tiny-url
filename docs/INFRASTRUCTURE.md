# Infrastructure (AWS, Terraform)

The URL-shortener runs on AWS ECS Fargate, provisioned by Terraform under [`infra/`](../infra).

## Topology

```
Internet
  → ALB (public subnets, :80)
    → ECS Fargate task (private subnets)
        ├─ nginx (frontend, :80)  ── proxies /api, /health, short codes to →
        └─ app   (FastAPI, :8000)
              ├─ RDS PostgreSQL 16 (private)
              └─ ElastiCache Redis 7 (private)
```

Both containers run in **one** task and share `localhost`; nginx proxies to `127.0.0.1:8000`
(prod build uses [`frontend/nginx.prod.conf`](../frontend/nginx.prod.conf)). The ALB only
talks to nginx. Runtime config (the `.env` contract: `DATABASE_URL`, `REDIS_URL`, `BASE_URL`,
`JWT_SECRET`) lives in SSM Parameter Store and is injected into the app container.

## State

State is **local** by default — `infra/terraform.tfstate` on disk (gitignored).
No S3 bucket or extra AWS setup is needed to `terraform init`; this suits a solo POC.

To move to shared/remote state (so CI and your machine share one state file):
run `AWS_REGION=<region> STATE_BUCKET=<unique> ./infra/bootstrap.sh`, swap the
`backend "local" {}` block in [`infra/versions.tf`](../infra/versions.tf) for the
`backend "s3"` block (bucket + region from bootstrap), then `terraform init -migrate-state`.

## One-time bootstrap

Ensure the GitHub OIDC provider exists (account-global), needed by the CI deploy role:
`aws iam create-open-id-connect-provider --url https://token.actions.githubusercontent.com --client-id-list sts.amazonaws.com`

## Apply

```bash
cp infra/terraform.tfvars.example infra/terraform.tfvars   # then fill in secrets
cd infra
terraform init
terraform apply
```

Required tfvars: `db_password`, `jwt_secret` (≥16 chars, not `dev-secret-change-me`),
`base_url` (set to the `alb_dns_name` output after first apply, then re-apply), `github_repo`.

## CI/CD

GitHub Actions ([`.github/workflows/ci-cd.yml`](../.github/workflows/ci-cd.yml)):
`test` → `build` (push app + frontend images to ECR via OIDC) → `deploy`
(`aws ecs update-service --force-new-deployment`, then wait for stable).

Set these **repo Variables** (no long-lived AWS keys — OIDC is used):
`AWS_REGION`, `AWS_DEPLOY_ROLE_ARN`, `ECR_APP_REPO`, `ECR_FRONTEND_REPO`,
`ECS_CLUSTER`, `ECS_SERVICE` — all taken from `terraform output`.

## Migrations

The app container's `command` runs `alembic upgrade head` before uvicorn on every task
start, against the RDS URL (sync driver via `ALEMBIC_DATABASE_URL`). For multi-task
deployments, move migrations to a dedicated one-off ECS task to avoid concurrent runs.

## Tear down

```bash
cd infra && terraform destroy
```
This removes everything Terraform manages. State is local (`infra/terraform.tfstate`),
so there is no separate backend to clean up. `skip_final_snapshot` and
`deletion_protection = false` on RDS mean the database is destroyed without a final snapshot —
fine for a POC, change for anything real.

## Cost note

This POC uses the smallest classes (`db.t4g.micro`, `cache.t4g.micro`, Fargate 0.5 vCPU/1GB,
one NAT gateway). The NAT gateway and ALB are the main always-on costs.
