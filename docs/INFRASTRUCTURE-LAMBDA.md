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

## Security notes (POC tradeoffs)

- The web Lambda **Function URL is `AuthType NONE`** and is not cryptographically restricted to
  CloudFront, so it is directly reachable if its URL is known — CloudFront is the intended front
  door but is not enforced. For production, add a CloudFront-injected shared-secret header checked
  by the app (or WAF / Lambda authorizer) and reject direct hits.
- SSM `SecureString` secrets are materialized into Lambda **environment variables** (visible in
  the console / `GetFunctionConfiguration`). Acceptable for a POC; for production read them from
  SSM at runtime or use Secrets Manager with the Lambda extension.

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
