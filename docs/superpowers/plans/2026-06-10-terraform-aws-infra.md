# Terraform AWS Infrastructure Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Provision the AWS infrastructure to run the URL-shortener (FastAPI app + nginx-served React frontend, Postgres, Redis) on ECS Fargate behind an ALB, with managed RDS Postgres and ElastiCache Redis, image storage in ECR, secrets in SSM Parameter Store, and Terraform remote state in S3 — then rewire the CI/CD pipeline to push images to ECR and trigger a real ECS rolling deploy.

**Architecture:** A single ECS Fargate **task definition** runs two containers that share the task's `localhost` network namespace: the FastAPI `app` (port 8000) and the `nginx` frontend (port 80, the public entrypoint that proxies `/api/`, `/health`, and short-code paths to `127.0.0.1:8000`). An Application Load Balancer forwards port 80/443 to the nginx container's port 80. RDS PostgreSQL 16 and ElastiCache Redis 7 run in private subnets; the ECS tasks reach them over security-group rules. Runtime config (the four-key `.env` contract: `DATABASE_URL`, `REDIS_URL`, `BASE_URL`, `JWT_SECRET`) is stored in SSM Parameter Store and injected into the `app` container as `secrets`. Terraform is split into focused files under `infra/`, uses an S3 + DynamoDB remote backend, and is parameterized so a single `terraform apply` stands up everything. The CI/CD `build` job is changed to push to **ECR** (ECS's native registry) instead of GHCR, and the `deploy` job is replaced with an AWS-credentialed `aws ecs update-service --force-new-deployment` that triggers a rolling deploy of the freshly-pushed image.

**Tech Stack:** Terraform ≥ 1.7, AWS provider ~> 5.0, AWS (VPC, ECS Fargate, ECR, ALB, RDS PostgreSQL 16, ElastiCache Redis 7, SSM Parameter Store, S3, DynamoDB, IAM, CloudWatch Logs), GitHub Actions with OIDC-assumed IAM role, Docker.

---

## Prerequisites (one-time, performed by the operator — NOT Terraform)

These bootstrap resources must exist before `terraform init`, because Terraform's own state lives in them. They are created once by hand (or a throwaway script) and never destroyed by the main config.

- An S3 bucket for Terraform state (globally unique name) with versioning enabled.
- A DynamoDB table for state locking (primary key `LockID`, type String).
- AWS credentials available locally with permission to create the resources in this plan.

Task 0 creates these. Everything after assumes they exist.

---

## File Structure

All Terraform lives under `infra/`. Files are split by responsibility so each is small enough to reason about in one read. Terraform loads every `*.tf` in the directory as one module, so file boundaries are organizational, not import boundaries.

| File | Responsibility | Action |
|------|----------------|--------|
| `infra/versions.tf` | Required Terraform & provider versions; S3 remote backend block | **Create** |
| `infra/variables.tf` | All input variables (region, names, sizes, secrets, image tag) | **Create** |
| `infra/providers.tf` | AWS provider config (region, default tags) | **Create** |
| `infra/network.tf` | VPC, public/private subnets, IGW, NAT, route tables | **Create** |
| `infra/security.tf` | Security groups: ALB, ECS tasks, RDS, Redis | **Create** |
| `infra/ecr.tf` | ECR repositories for the app and frontend images | **Create** |
| `infra/database.tf` | RDS PostgreSQL 16 instance + subnet group | **Create** |
| `infra/redis.tf` | ElastiCache Redis 7 replication group + subnet group | **Create** |
| `infra/secrets.tf` | SSM Parameter Store entries for the four runtime config keys | **Create** |
| `infra/alb.tf` | Application Load Balancer, target group, listener | **Create** |
| `infra/iam.tf` | ECS execution + task roles; GitHub OIDC deploy role | **Create** |
| `infra/ecs.tf` | ECS cluster, two-container task definition, service, log group | **Create** |
| `infra/outputs.tf` | ALB DNS, ECR repo URLs, cluster/service names, deploy role ARN | **Create** |
| `infra/terraform.tfvars.example` | Example values for all required variables (no real secrets) | **Create** |
| `infra/.gitignore` | Ignore `*.tfvars`, `.terraform/`, `*.tfstate*` | **Create** |
| `frontend/nginx.prod.conf` | Prod nginx config proxying to `127.0.0.1:8000` (same-task localhost) instead of the compose service name `app` | **Create** |
| `frontend/Dockerfile` | Add a build arg selecting which nginx conf to copy (default = dev compose conf) | **Modify** |
| `.github/workflows/ci-cd.yml` | Change `build` to push to ECR; replace `deploy` with ECS rolling deploy via OIDC | **Modify** (or **Create** if CI/CD plan not yet executed) |
| `docs/INFRASTRUCTURE.md` | How the AWS infra maps to the app, how to apply/destroy, required GitHub secrets/vars | **Create** |

**Design note — why two containers in one task (not two services):** The existing [`frontend/nginx.conf`](../../../frontend/nginx.conf) proxies to `http://app:8000` by Docker-compose service name. The lowest-friction port is to keep that exact topology: co-locate both containers in one Fargate task so they share `localhost`, and point nginx at `127.0.0.1:8000`. The ALB only ever talks to nginx (port 80); the app container is never directly exposed. This mirrors compose, where only the frontend publishes a port the user hits.

**Design note — why ECR instead of GHCR for deploy:** ECS pulling from a *private* GHCR repo requires storing a GitHub PAT as a registry-auth secret on the task definition. ECR is IAM-native — the task execution role pulls without any stored credential. The original CI/CD plan pushed to GHCR; this plan changes the registry to ECR so the ECS task can pull with zero extra secrets. (If GHCR images are still wanted for other consumers, the build job can push to both; this plan pushes only to ECR to keep it simple.)

**Design note — the `.env` contract is unchanged:** The four required keys (`DATABASE_URL`, `REDIS_URL`, `BASE_URL`, `JWT_SECRET`) from [`app/core/config.py`](../../../app/core/config.py) are exactly what's stored in SSM and injected into the `app` container. `JWT_SECRET` must never be the insecure default `dev-secret-change-me`; Terraform validates this on the variable.

**Design note — migrations:** The app's [`Dockerfile`](../../../Dockerfile) `CMD` already runs `alembic upgrade head` before `uvicorn`, hardcoding the compose DB URL. The task definition overrides the app container's `command` so migrations run against the real RDS URL on every task start (acceptable for a single-task POC; for multi-task you'd move this to a one-off migration task — noted in `docs/INFRASTRUCTURE.md`).

---

### Task 0: Bootstrap the Terraform remote-state backend

Create the S3 bucket and DynamoDB lock table that hold Terraform state. These cannot be managed by the config that uses them (chicken-and-egg), so they're created out-of-band here.

**Files:**
- Create: `infra/bootstrap.sh`

- [ ] **Step 1: Create the bootstrap script**

Create `infra/bootstrap.sh`:

```bash
#!/usr/bin/env bash
# One-time creation of the Terraform remote-state backend (S3 + DynamoDB).
# These resources are NOT managed by the main Terraform config (they hold its state).
# Usage: AWS_REGION=ap-south-1 STATE_BUCKET=my-tf-state-bucket ./infra/bootstrap.sh
set -euo pipefail

: "${AWS_REGION:?set AWS_REGION}"
: "${STATE_BUCKET:?set STATE_BUCKET (must be globally unique)}"
LOCK_TABLE="${LOCK_TABLE:-url-shortener-tf-locks}"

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

echo "Creating lock table: ${LOCK_TABLE}"
aws dynamodb create-table \
  --table-name "${LOCK_TABLE}" \
  --attribute-definitions AttributeName=LockID,AttributeType=S \
  --key-schema AttributeName=LockID,KeyType=HASH \
  --billing-mode PAY_PER_REQUEST \
  --region "${AWS_REGION}" >/dev/null

echo "OK: backend ready. Bucket=${STATE_BUCKET} Table=${LOCK_TABLE}"
echo "Put these into infra/versions.tf backend block and re-run 'terraform init'."
```

- [ ] **Step 2: Make it executable**

Run: `chmod +x infra/bootstrap.sh`

- [ ] **Step 3: Verify the script parses (no execution)**

Run: `bash -n infra/bootstrap.sh && echo OK`
Expected: prints `OK` (syntax check only; does not create anything).

- [ ] **Step 4: Commit**

```bash
git add infra/bootstrap.sh
git commit -m "infra: add Terraform remote-state bootstrap script"
```

---

### Task 1: Terraform versions + remote backend

Pin Terraform and the AWS provider, and declare the S3 backend. The backend block uses literal placeholder values you replace with the Task 0 bucket/table.

**Files:**
- Create: `infra/versions.tf`

- [ ] **Step 1: Create `infra/versions.tf`**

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
  # Replace bucket/region with what infra/bootstrap.sh created, then run:
  #   terraform init
  backend "s3" {
    bucket         = "REPLACE_WITH_STATE_BUCKET"
    key            = "url-shortener/terraform.tfstate"
    region         = "REPLACE_WITH_AWS_REGION"
    dynamodb_table = "url-shortener-tf-locks"
    encrypt        = true
  }
}
```

- [ ] **Step 2: Verify the file is syntactically valid HCL**

Run: `cd infra && terraform fmt -check versions.tf; cd ..`
Expected: no output and exit 0 (file is already canonically formatted). If `terraform` is not installed, install it first (see `docs/INFRASTRUCTURE.md` Task 16) — every later step needs it.

- [ ] **Step 3: Commit**

```bash
git add infra/versions.tf
git commit -m "infra: pin terraform/aws provider and declare s3 backend"
```

---

### Task 2: Input variables

Declare every input the config needs. Secrets (`jwt_secret`, `db_password`) are marked `sensitive`. `jwt_secret` has a validation rejecting the insecure default.

**Files:**
- Create: `infra/variables.tf`

- [ ] **Step 1: Create `infra/variables.tf`**

```hcl
variable "aws_region" {
  description = "AWS region to deploy into"
  type        = string
  default     = "ap-south-1"
}

variable "project_name" {
  description = "Name prefix for all resources"
  type        = string
  default     = "url-shortener"
}

variable "vpc_cidr" {
  description = "CIDR block for the VPC"
  type        = string
  default     = "10.20.0.0/16"
}

variable "az_count" {
  description = "Number of Availability Zones to span (>=2 for RDS/ALB)"
  type        = number
  default     = 2
}

variable "app_image_tag" {
  description = "Image tag (git SHA) for the FastAPI app container in ECR"
  type        = string
  default     = "latest"
}

variable "frontend_image_tag" {
  description = "Image tag (git SHA) for the nginx frontend container in ECR"
  type        = string
  default     = "latest"
}

variable "app_cpu" {
  description = "Fargate task CPU units (1024 = 1 vCPU)"
  type        = number
  default     = 512
}

variable "app_memory" {
  description = "Fargate task memory (MiB)"
  type        = number
  default     = 1024
}

variable "desired_count" {
  description = "Number of ECS tasks to run"
  type        = number
  default     = 1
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
  description = "Public base URL used to build short links (e.g. https://sho.rt). Set to the ALB DNS or a custom domain."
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

Run: `cd infra && terraform fmt -check variables.tf; cd ..`
Expected: no output, exit 0.

- [ ] **Step 3: Commit**

```bash
git add infra/variables.tf
git commit -m "infra: declare input variables with sensitive + jwt validation"
```

---

### Task 3: Provider configuration

Configure the AWS provider with the region variable and default tags applied to every resource.

**Files:**
- Create: `infra/providers.tf`

- [ ] **Step 1: Create `infra/providers.tf`**

```hcl
provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project   = var.project_name
      ManagedBy = "terraform"
    }
  }
}

# AZs available in the chosen region; sliced to var.az_count where needed.
data "aws_availability_zones" "available" {
  state = "available"
}
```

- [ ] **Step 2: Verify formatting**

Run: `cd infra && terraform fmt -check providers.tf; cd ..`
Expected: no output, exit 0.

- [ ] **Step 3: Commit**

```bash
git add infra/providers.tf
git commit -m "infra: configure aws provider with default tags"
```

---

### Task 4: Networking (VPC, subnets, NAT)

A VPC with one public and one private subnet per AZ. Public subnets host the ALB and the NAT gateway; private subnets host ECS tasks, RDS, and Redis. ECS tasks reach the internet (to pull from ECR via its VPC path / general egress) through the NAT.

**Files:**
- Create: `infra/network.tf`

- [ ] **Step 1: Create `infra/network.tf`**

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

Run: `cd infra && terraform fmt -check network.tf; cd ..`
Expected: no output, exit 0.

- [ ] **Step 3: Commit**

```bash
git add infra/network.tf
git commit -m "infra: VPC, public/private subnets, IGW, NAT, routes"
```

---

### Task 5: Security groups

Four SGs with least-privilege rules: ALB allows 80/443 from the internet; ECS tasks allow 80 only from the ALB; RDS allows 5432 only from ECS tasks; Redis allows 6379 only from ECS tasks. All allow outbound anywhere.

**Files:**
- Create: `infra/security.tf`

- [ ] **Step 1: Create `infra/security.tf`**

```hcl
resource "aws_security_group" "alb" {
  name        = "${var.project_name}-alb-sg"
  description = "ALB ingress from internet"
  vpc_id      = aws_vpc.main.id

  ingress {
    description = "HTTP"
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  ingress {
    description = "HTTPS"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = { Name = "${var.project_name}-alb-sg" }
}

resource "aws_security_group" "ecs" {
  name        = "${var.project_name}-ecs-sg"
  description = "ECS tasks: nginx port 80 from ALB only"
  vpc_id      = aws_vpc.main.id

  ingress {
    description     = "nginx from ALB"
    from_port       = 80
    to_port         = 80
    protocol        = "tcp"
    security_groups = [aws_security_group.alb.id]
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = { Name = "${var.project_name}-ecs-sg" }
}

resource "aws_security_group" "rds" {
  name        = "${var.project_name}-rds-sg"
  description = "Postgres 5432 from ECS tasks only"
  vpc_id      = aws_vpc.main.id

  ingress {
    description     = "Postgres from ECS"
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.ecs.id]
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
  description = "Redis 6379 from ECS tasks only"
  vpc_id      = aws_vpc.main.id

  ingress {
    description     = "Redis from ECS"
    from_port       = 6379
    to_port         = 6379
    protocol        = "tcp"
    security_groups = [aws_security_group.ecs.id]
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

Run: `cd infra && terraform fmt -check security.tf; cd ..`
Expected: no output, exit 0.

- [ ] **Step 3: Commit**

```bash
git add infra/security.tf
git commit -m "infra: least-privilege security groups for alb/ecs/rds/redis"
```

---

### Task 6: ECR repositories

Two private ECR repos — one for the app image, one for the frontend image — with image scanning on push and a lifecycle policy that expires untagged images.

**Files:**
- Create: `infra/ecr.tf`

- [ ] **Step 1: Create `infra/ecr.tf`**

```hcl
resource "aws_ecr_repository" "app" {
  name                 = "${var.project_name}-app"
  image_tag_mutability = "MUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }

  tags = { Name = "${var.project_name}-app" }
}

resource "aws_ecr_repository" "frontend" {
  name                 = "${var.project_name}-frontend"
  image_tag_mutability = "MUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }

  tags = { Name = "${var.project_name}-frontend" }
}

# Expire untagged images so the repos don't accumulate dangling layers.
locals {
  ecr_lifecycle_policy = jsonencode({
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

resource "aws_ecr_lifecycle_policy" "app" {
  repository = aws_ecr_repository.app.name
  policy     = local.ecr_lifecycle_policy
}

resource "aws_ecr_lifecycle_policy" "frontend" {
  repository = aws_ecr_repository.frontend.name
  policy     = local.ecr_lifecycle_policy
}
```

- [ ] **Step 2: Verify formatting**

Run: `cd infra && terraform fmt -check ecr.tf; cd ..`
Expected: no output, exit 0.

- [ ] **Step 3: Commit**

```bash
git add infra/ecr.tf
git commit -m "infra: ECR repos for app and frontend with scan + lifecycle"
```

---

### Task 7: RDS PostgreSQL 16

A single-AZ `db.t4g.micro` Postgres 16 instance in the private subnets, reachable only from ECS tasks. Credentials come from variables; the resulting connection string is assembled in `secrets.tf` (Task 9).

**Files:**
- Create: `infra/database.tf`

- [ ] **Step 1: Create `infra/database.tf`**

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

Run: `cd infra && terraform fmt -check database.tf; cd ..`
Expected: no output, exit 0.

- [ ] **Step 3: Commit**

```bash
git add infra/database.tf
git commit -m "infra: RDS PostgreSQL 16 in private subnets"
```

---

### Task 8: ElastiCache Redis 7

A single-node Redis 7 replication group in the private subnets, reachable only from ECS tasks. Single node keeps the POC cheap; the resource type supports scaling later.

**Files:**
- Create: `infra/redis.tf`

- [ ] **Step 1: Create `infra/redis.tf`**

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

Run: `cd infra && terraform fmt -check redis.tf; cd ..`
Expected: no output, exit 0.

- [ ] **Step 3: Commit**

```bash
git add infra/redis.tf
git commit -m "infra: ElastiCache Redis 7 single node in private subnets"
```

---

### Task 9: SSM Parameter Store secrets (the `.env` contract)

Store the four runtime config keys as SSM parameters. `DATABASE_URL` and `REDIS_URL` are assembled from the RDS/Redis resource attributes so they're always correct. `app/core/config.py` expects the async driver in `DATABASE_URL`, but the Dockerfile runs alembic with the sync driver via `ALEMBIC_DATABASE_URL` (handled in the task definition, Task 11).

**Files:**
- Create: `infra/secrets.tf`

- [ ] **Step 1: Create `infra/secrets.tf`**

```hcl
locals {
  # app/core/config.py expects the asyncpg driver for runtime DB access.
  database_url = "postgresql+asyncpg://${var.db_username}:${var.db_password}@${aws_db_instance.main.address}:5432/${var.db_name}"
  # Alembic in the Dockerfile uses the sync psycopg2 driver.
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

Run: `cd infra && terraform fmt -check secrets.tf; cd ..`
Expected: no output, exit 0.

- [ ] **Step 3: Commit**

```bash
git add infra/secrets.tf
git commit -m "infra: SSM Parameter Store entries for the .env contract"
```

---

### Task 10: ALB + target group + listener

An internet-facing ALB in the public subnets, forwarding HTTP/80 to a target group of ECS tasks on container port 80 (nginx). Health checks hit `/health`, which nginx passes through to the app.

**Files:**
- Create: `infra/alb.tf`

- [ ] **Step 1: Create `infra/alb.tf`**

```hcl
resource "aws_lb" "main" {
  name               = "${var.project_name}-alb"
  internal           = false
  load_balancer_type = "application"
  security_groups    = [aws_security_group.alb.id]
  subnets            = aws_subnet.public[*].id

  tags = { Name = "${var.project_name}-alb" }
}

resource "aws_lb_target_group" "app" {
  name        = "${var.project_name}-tg"
  port        = 80
  protocol    = "HTTP"
  vpc_id      = aws_vpc.main.id
  target_type = "ip" # Fargate uses awsvpc networking -> IP targets

  health_check {
    path                = "/health"
    port                = "traffic-port"
    healthy_threshold   = 2
    unhealthy_threshold = 5
    timeout             = 5
    interval            = 30
    matcher             = "200"
  }

  tags = { Name = "${var.project_name}-tg" }
}

resource "aws_lb_listener" "http" {
  load_balancer_arn = aws_lb.main.arn
  port              = 80
  protocol          = "HTTP"

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.app.arn
  }
}
```

- [ ] **Step 2: Verify formatting**

Run: `cd infra && terraform fmt -check alb.tf; cd ..`
Expected: no output, exit 0.

- [ ] **Step 3: Commit**

```bash
git add infra/alb.tf
git commit -m "infra: ALB, IP target group, HTTP listener with /health check"
```

---

### Task 11: IAM roles (ECS execution, ECS task, GitHub OIDC deploy)

Three roles:
1. **Execution role** — lets ECS pull from ECR, write logs, and read the SSM parameters injected as `secrets`.
2. **Task role** — the app's own runtime identity (no AWS API calls needed today, but present for least-privilege extensibility).
3. **GitHub OIDC deploy role** — assumed by GitHub Actions (no long-lived keys) to push to ECR and force an ECS deploy.

**Files:**
- Create: `infra/iam.tf`

- [ ] **Step 1: Create `infra/iam.tf`**

```hcl
data "aws_caller_identity" "current" {}

# ---------- ECS task execution role ----------
data "aws_iam_policy_document" "ecs_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "ecs_execution" {
  name               = "${var.project_name}-ecs-execution"
  assume_role_policy = data.aws_iam_policy_document.ecs_assume.json
}

resource "aws_iam_role_policy_attachment" "ecs_execution_managed" {
  role       = aws_iam_role.ecs_execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

# Allow the execution role to read the SSM parameters injected as container secrets.
data "aws_iam_policy_document" "ssm_read" {
  statement {
    actions = ["ssm:GetParameters"]
    resources = [
      aws_ssm_parameter.database_url.arn,
      aws_ssm_parameter.alembic_database_url.arn,
      aws_ssm_parameter.redis_url.arn,
      aws_ssm_parameter.base_url.arn,
      aws_ssm_parameter.jwt_secret.arn,
    ]
  }
}

resource "aws_iam_role_policy" "ecs_execution_ssm" {
  name   = "${var.project_name}-ssm-read"
  role   = aws_iam_role.ecs_execution.id
  policy = data.aws_iam_policy_document.ssm_read.json
}

# ---------- ECS task role (runtime identity) ----------
resource "aws_iam_role" "ecs_task" {
  name               = "${var.project_name}-ecs-task"
  assume_role_policy = data.aws_iam_policy_document.ecs_assume.json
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
  # Push images to ECR.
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

  # Trigger a rolling ECS deploy.
  statement {
    actions = [
      "ecs:UpdateService",
      "ecs:DescribeServices",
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

Run: `cd infra && terraform fmt -check iam.tf; cd ..`
Expected: no output, exit 0.

**Note (documented, not a code step):** This assumes the GitHub OIDC identity provider already exists in the account (`data "aws_iam_openid_connect_provider" "github"`). It is account-global and usually created once. If it does not exist, the operator creates it once via:
`aws iam create-open-id-connect-provider --url https://token.actions.githubusercontent.com --client-id-list sts.amazonaws.com`
This is recorded in `docs/INFRASTRUCTURE.md` (Task 15).

- [ ] **Step 3: Commit**

```bash
git add infra/iam.tf
git commit -m "infra: IAM execution/task roles + GitHub OIDC deploy role"
```

---

### Task 12: ECS cluster, two-container task definition, service

The core compute. One task definition with two containers sharing `localhost`:
- `app` (FastAPI, port 8000): pulls `${ECR}/url-shortener-app:<tag>`, runs alembic then uvicorn, gets the four config keys injected from SSM.
- `frontend` (nginx, port 80): pulls `${ECR}/url-shortener-frontend:<tag>`, proxies to `127.0.0.1:8000`, `depends_on` app being healthy.

The service places tasks in private subnets, registers nginx (port 80) with the ALB target group.

**Files:**
- Create: `infra/ecs.tf`

- [ ] **Step 1: Create `infra/ecs.tf`**

```hcl
resource "aws_ecs_cluster" "main" {
  name = "${var.project_name}-cluster"
}

resource "aws_cloudwatch_log_group" "app" {
  name              = "/ecs/${var.project_name}"
  retention_in_days = 14
}

locals {
  ecr_app_url      = aws_ecr_repository.app.repository_url
  ecr_frontend_url = aws_ecr_repository.frontend.repository_url
}

resource "aws_ecs_task_definition" "main" {
  family                   = var.project_name
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.app_cpu
  memory                   = var.app_memory
  execution_role_arn       = aws_iam_role.ecs_execution.arn
  task_role_arn            = aws_iam_role.ecs_task.arn

  container_definitions = jsonencode([
    {
      name      = "app"
      image     = "${local.ecr_app_url}:${var.app_image_tag}"
      essential = true

      # Run migrations (sync driver) then start uvicorn. ALEMBIC_DATABASE_URL is
      # injected as a secret; the app reads DATABASE_URL (async) at runtime.
      command = [
        "sh", "-c",
        "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"
      ]

      portMappings = [
        { containerPort = 8000, protocol = "tcp" }
      ]

      secrets = [
        { name = "DATABASE_URL", valueFrom = aws_ssm_parameter.database_url.arn },
        { name = "ALEMBIC_DATABASE_URL", valueFrom = aws_ssm_parameter.alembic_database_url.arn },
        { name = "REDIS_URL", valueFrom = aws_ssm_parameter.redis_url.arn },
        { name = "BASE_URL", valueFrom = aws_ssm_parameter.base_url.arn },
        { name = "JWT_SECRET", valueFrom = aws_ssm_parameter.jwt_secret.arn },
      ]

      logConfiguration = {
        logDriver = "awslogs"
        options = {
          "awslogs-group"         = aws_cloudwatch_log_group.app.name
          "awslogs-region"        = var.aws_region
          "awslogs-stream-prefix" = "app"
        }
      }
    },
    {
      name      = "frontend"
      image     = "${local.ecr_frontend_url}:${var.frontend_image_tag}"
      essential = true

      dependsOn = [
        { containerName = "app", condition = "START" }
      ]

      portMappings = [
        { containerPort = 80, protocol = "tcp" }
      ]

      logConfiguration = {
        logDriver = "awslogs"
        options = {
          "awslogs-group"         = aws_cloudwatch_log_group.app.name
          "awslogs-region"        = var.aws_region
          "awslogs-stream-prefix" = "frontend"
        }
      }
    }
  ])
}

resource "aws_ecs_service" "main" {
  name            = "${var.project_name}-svc"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.main.arn
  desired_count   = var.desired_count
  launch_type     = "FARGATE"

  network_configuration {
    subnets          = aws_subnet.private[*].id
    security_groups  = [aws_security_group.ecs.id]
    assign_public_ip = false
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.app.arn
    container_name   = "frontend"
    container_port   = 80
  }

  depends_on = [aws_lb_listener.http]

  # CI deploys by pushing a new image and forcing a new deployment with the same
  # task def tag ("latest"); ignore task_definition drift so TF doesn't fight CI.
  lifecycle {
    ignore_changes = [task_definition]
  }
}
```

- [ ] **Step 2: Verify formatting**

Run: `cd infra && terraform fmt -check ecs.tf; cd ..`
Expected: no output, exit 0.

- [ ] **Step 3: Validate the JSON inside `jsonencode` is well-formed (offline)**

Run: `cd infra && terraform fmt -check . && cd ..`
Expected: no output, exit 0 across all files. (Full `terraform validate` requires `init` against the real backend; run it in Task 14.)

- [ ] **Step 4: Commit**

```bash
git add infra/ecs.tf
git commit -m "infra: ECS cluster, 2-container task def (app+nginx), service"
```

---

### Task 13: Outputs + tfvars example + .gitignore

Expose the values operators and CI need: ALB DNS (the public URL), ECR repo URLs (push targets), cluster/service names (deploy target), and the deploy role ARN (CI assumes it). Add a tfvars example and a `.gitignore` so real secrets/state never get committed.

**Files:**
- Create: `infra/outputs.tf`
- Create: `infra/terraform.tfvars.example`
- Create: `infra/.gitignore`

- [ ] **Step 1: Create `infra/outputs.tf`**

```hcl
output "alb_dns_name" {
  description = "Public DNS of the load balancer (the app URL)"
  value       = aws_lb.main.dns_name
}

output "ecr_app_repository_url" {
  description = "ECR repo URL for the app image"
  value       = aws_ecr_repository.app.repository_url
}

output "ecr_frontend_repository_url" {
  description = "ECR repo URL for the frontend image"
  value       = aws_ecr_repository.frontend.repository_url
}

output "ecs_cluster_name" {
  description = "ECS cluster name"
  value       = aws_ecs_cluster.main.name
}

output "ecs_service_name" {
  description = "ECS service name"
  value       = aws_ecs_service.main.name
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

- [ ] **Step 2: Create `infra/terraform.tfvars.example`**

```hcl
aws_region   = "ap-south-1"
project_name = "url-shortener"

# Secrets — copy to terraform.tfvars (gitignored) and fill with real values.
db_password = "REPLACE_WITH_STRONG_DB_PASSWORD"
jwt_secret  = "REPLACE_WITH_LONG_RANDOM_STRING_AT_LEAST_16_CHARS"

# Public base URL for short links. Use the ALB DNS after first apply, or a custom domain.
base_url = "http://REPLACE_WITH_ALB_DNS_OR_DOMAIN"

# Used to scope the GitHub OIDC deploy role to this repo's main branch.
github_repo = "REPLACE_WITH_OWNER/REPO"

# Image tags default to "latest"; CI passes git SHAs.
# app_image_tag      = "latest"
# frontend_image_tag = "latest"
```

- [ ] **Step 3: Create `infra/.gitignore`**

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

- [ ] **Step 4: Verify formatting of the HCL files**

Run: `cd infra && terraform fmt -check outputs.tf terraform.tfvars.example; cd ..`
Expected: no output, exit 0.

- [ ] **Step 5: Commit**

```bash
git add infra/outputs.tf infra/terraform.tfvars.example infra/.gitignore
git commit -m "infra: outputs, tfvars example, gitignore for secrets/state"
```

---

### Task 14: Production nginx config (proxy to localhost) + frontend Dockerfile build arg

In ECS the two containers share `localhost`, so nginx must proxy to `127.0.0.1:8000`, not the compose service name `app`. Add a prod nginx config and let the Dockerfile pick which one to bake in via a build arg, defaulting to the existing dev config so compose is unaffected.

**Files:**
- Create: `frontend/nginx.prod.conf`
- Modify: `frontend/Dockerfile`

- [ ] **Step 1: Create `frontend/nginx.prod.conf`**

This is identical to [`frontend/nginx.conf`](../../../frontend/nginx.conf) except every `proxy_pass http://app:8000` becomes `http://127.0.0.1:8000` (same-task localhost in Fargate).

```nginx
server {
    listen 80;
    server_name _;

    root /usr/share/nginx/html;
    index index.html;

    # Backend API — forward to the app container over the shared task localhost.
    location /api/ {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    # Health check passthrough (the ALB hits /health).
    location = /health {
        proxy_pass http://127.0.0.1:8000/health;
    }

    # SPA application routes — always serve the app shell.
    location = / {
        try_files /index.html =404;
    }
    location = /login    { try_files /index.html =404; }
    location = /register { try_files /index.html =404; }
    location = /dashboard { try_files /index.html =404; }

    # Hashed build assets and other real static files.
    location /assets/ {
        try_files $uri =404;
    }

    # Everything else single-segment (e.g. /SUdEmnk short codes) -> backend redirect.
    location / {
        try_files $uri @backend;
    }

    location @backend {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

- [ ] **Step 2: Modify `frontend/Dockerfile` to select the nginx conf via build arg**

Replace the serve stage. Find:

```dockerfile
# --- serve stage ---
FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
```

Replace with:

```dockerfile
# --- serve stage ---
FROM nginx:1.27-alpine
# NGINX_CONF selects the upstream topology:
#   nginx.conf      (default) -> proxies to compose service "app"  (docker-compose)
#   nginx.prod.conf           -> proxies to 127.0.0.1:8000         (ECS same-task)
ARG NGINX_CONF=nginx.conf
COPY ${NGINX_CONF} /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
```

- [ ] **Step 3: Verify the dev (default) build still uses the compose config**

Run: `docker build -t frontend:devcheck ./frontend && docker run --rm frontend:devcheck cat /etc/nginx/conf.d/default.conf | grep -q "http://app:8000" && echo "DEV OK"`
Expected: prints `DEV OK` — the default build still proxies to the compose service name, so `docker compose up` is unaffected.

- [ ] **Step 4: Verify the prod build uses localhost**

Run: `docker build --build-arg NGINX_CONF=nginx.prod.conf -t frontend:prodcheck ./frontend && docker run --rm frontend:prodcheck cat /etc/nginx/conf.d/default.conf | grep -q "http://127.0.0.1:8000" && echo "PROD OK"`
Expected: prints `PROD OK` — the prod build proxies to localhost for the ECS same-task topology.

- [ ] **Step 5: Commit**

```bash
git add frontend/nginx.prod.conf frontend/Dockerfile
git commit -m "feat(fe): prod nginx config (localhost upstream) selectable via build arg"
```

---

### Task 15: First Terraform apply (manual, operator-run)

Initialize against the real backend, plan, and apply to stand up the infrastructure. This is the one place that touches real AWS and costs money; it's operator-run, not automated. Each step has the exact command and what to look for.

**Files:**
- None (operations only)

- [ ] **Step 1: Bootstrap the backend (once)**

Run:
```bash
AWS_REGION=ap-south-1 STATE_BUCKET=<your-unique-bucket> ./infra/bootstrap.sh
```
Expected: ends with `OK: backend ready.` Then edit `infra/versions.tf`, replacing `REPLACE_WITH_STATE_BUCKET` and `REPLACE_WITH_AWS_REGION` with the bucket name and region you just used. Commit that edit:
```bash
git add infra/versions.tf && git commit -m "infra: set real s3 backend bucket/region"
```

- [ ] **Step 2: Ensure the GitHub OIDC provider exists (once per account)**

Run: `aws iam list-open-id-connect-providers | grep -q token.actions.githubusercontent.com && echo EXISTS || echo MISSING`
If `MISSING`, create it:
```bash
aws iam create-open-id-connect-provider \
  --url https://token.actions.githubusercontent.com \
  --client-id-list sts.amazonaws.com
```
Expected after creation: re-running the list command prints `EXISTS`.

- [ ] **Step 3: Create your real tfvars**

Run: `cp infra/terraform.tfvars.example infra/terraform.tfvars`
Then edit `infra/terraform.tfvars` and fill `db_password`, `jwt_secret` (≥16 chars, not the dev default), `base_url` (use a placeholder like `http://pending` for now — you'll update it to the ALB DNS after apply), and `github_repo`. This file is gitignored.

- [ ] **Step 4: Initialize Terraform**

Run: `cd infra && terraform init`
Expected: `Terraform has been successfully initialized!` and the S3 backend is configured.

- [ ] **Step 5: Validate the full config**

Run: `cd infra && terraform validate`
Expected: `Success! The configuration is valid.`

- [ ] **Step 6: Plan**

Run: `cd infra && terraform plan -out=tfplan`
Expected: a plan adding ~30 resources (VPC, subnets, SGs, ECR x2, RDS, Redis, SSM x5, ALB+TG+listener, IAM roles, ECS cluster/taskdef/service, log group). No errors. The ECS service will reference image tag `latest`, which doesn't exist in ECR yet — that's fine; the service will be created and stabilize once CI pushes an image (Task 17).

- [ ] **Step 7: Apply**

Run: `cd infra && terraform apply tfplan`
Expected: `Apply complete!` with outputs printed, including `alb_dns_name`, `ecr_app_repository_url`, `ecr_frontend_repository_url`, `ecs_cluster_name`, `ecs_service_name`, `github_deploy_role_arn`.

- [ ] **Step 8: Set `base_url` to the real ALB DNS and re-apply**

Edit `infra/terraform.tfvars`, set `base_url = "http://<alb_dns_name from outputs>"`, then:
Run: `cd infra && terraform apply -auto-approve`
Expected: only the `BASE_URL` SSM parameter changes. (This is why short links need the public host; until images deploy, the URL just won't serve yet.)

- [ ] **Step 9: Record the outputs for CI**

Run: `cd infra && terraform output`
Expected: copy `github_deploy_role_arn`, `ecr_app_repository_url`, `ecr_frontend_repository_url`, `ecs_cluster_name`, `ecs_service_name`, `aws_region` — these become GitHub repo variables/secrets in Task 16.

---

### Task 16: Rewire CI/CD — push to ECR and deploy to ECS

Change the pipeline so `build` authenticates to AWS via OIDC and pushes both images to ECR, and `deploy` forces a rolling ECS deployment. This **replaces** the GHCR build and placeholder deploy from the CI/CD plan. If `.github/workflows/ci-cd.yml` doesn't exist yet (CI/CD plan not executed), create it with the `test` job from that plan plus the jobs below.

**Files:**
- Modify (or Create): `.github/workflows/ci-cd.yml`

**GitHub config required first (operator, in repo Settings):**
- **Variables** (Settings → Secrets and variables → Actions → Variables): `AWS_REGION`, `AWS_DEPLOY_ROLE_ARN` (= `github_deploy_role_arn` output), `ECR_APP_REPO` (= `ecr_app_repository_url`), `ECR_FRONTEND_REPO` (= `ecr_frontend_repository_url`), `ECS_CLUSTER` (= `ecs_cluster_name`), `ECS_SERVICE` (= `ecs_service_name`).
- No long-lived AWS keys are stored — auth is via OIDC.

- [ ] **Step 1: Ensure the `test` job exists**

If `.github/workflows/ci-cd.yml` already has a `test` job (from the CI/CD plan), leave it unchanged. If the file does not exist, create it with exactly the `test` job from `docs/superpowers/plans/2026-06-09-cicd-pipeline.md` Task 3 (pytest against an ephemeral Postgres service, `TEST_DATABASE_URL` env). Do not re-derive it here — copy it verbatim from that plan so the two stay consistent.

- [ ] **Step 2: Replace/add the `build` job (push both images to ECR)**

Ensure the workflow has top-level OIDC permissions and replace any GHCR `build` job with this:

```yaml
permissions:
  id-token: write   # required for OIDC
  contents: read

jobs:
  # ... (test job stays as-is) ...

  build:
    needs: test
    if: github.event_name == 'push' && github.ref == 'refs/heads/main'
    runs-on: ubuntu-latest
    permissions:
      id-token: write
      contents: read
    steps:
      - uses: actions/checkout@v4

      - name: Configure AWS credentials (OIDC)
        uses: aws-actions/configure-aws-credentials@v4
        with:
          role-to-assume: ${{ vars.AWS_DEPLOY_ROLE_ARN }}
          aws-region: ${{ vars.AWS_REGION }}

      - name: Log in to Amazon ECR
        uses: aws-actions/amazon-ecr-login@v2

      - name: Build and push app image
        uses: docker/build-push-action@v6
        with:
          context: .
          push: true
          tags: |
            ${{ vars.ECR_APP_REPO }}:${{ github.sha }}
            ${{ vars.ECR_APP_REPO }}:latest

      - name: Build and push frontend image (prod nginx)
        uses: docker/build-push-action@v6
        with:
          context: ./frontend
          push: true
          build-args: |
            NGINX_CONF=nginx.prod.conf
          tags: |
            ${{ vars.ECR_FRONTEND_REPO }}:${{ github.sha }}
            ${{ vars.ECR_FRONTEND_REPO }}:latest
```

- [ ] **Step 3: Replace the placeholder `deploy` job with a real ECS rolling deploy**

```yaml
  deploy:
    needs: build
    if: github.event_name == 'push' && github.ref == 'refs/heads/main'
    runs-on: ubuntu-latest
    environment: production
    permissions:
      id-token: write
      contents: read
    steps:
      - name: Configure AWS credentials (OIDC)
        uses: aws-actions/configure-aws-credentials@v4
        with:
          role-to-assume: ${{ vars.AWS_DEPLOY_ROLE_ARN }}
          aws-region: ${{ vars.AWS_REGION }}

      - name: Force a new ECS deployment (pulls :latest just pushed)
        run: |
          aws ecs update-service \
            --cluster "${{ vars.ECS_CLUSTER }}" \
            --service "${{ vars.ECS_SERVICE }}" \
            --force-new-deployment

      - name: Wait for the service to stabilize
        run: |
          aws ecs wait services-stable \
            --cluster "${{ vars.ECS_CLUSTER }}" \
            --services "${{ vars.ECS_SERVICE }}"
          echo "Deploy complete — new tasks are running and healthy."
```

- [ ] **Step 4: Validate the YAML parses**

Run: `python3.12 -c "import yaml; yaml.safe_load(open('.github/workflows/ci-cd.yml'))" && echo OK`
Expected: prints `OK`. (If `python3.12` lacks PyYAML, use `.venv/bin/python` — PyYAML ships transitively.)

- [ ] **Step 5: Commit**

```bash
git add .github/workflows/ci-cd.yml
git commit -m "ci: push images to ECR and roll out ECS deploy via OIDC"
```

---

### Task 17: End-to-end verification (operator-run)

Confirm the wired pipeline actually deploys and the app serves through the ALB.

**Files:**
- None (operations only)

- [ ] **Step 1: Trigger the pipeline**

Push the branch to `main` (or merge the PR). Watch the Actions run: `test` → `build` → `deploy` should all pass. `build` pushes both images to ECR; `deploy` forces a new deployment and waits for stability.

- [ ] **Step 2: Confirm the ECS service is healthy**

Run: `aws ecs describe-services --cluster <ecs_cluster_name> --services <ecs_service_name> --query 'services[0].deployments[0].{status:status,running:runningCount,desired:desiredCount}'`
Expected: `status: PRIMARY`, `running` equals `desired` (1).

- [ ] **Step 3: Confirm the target group is healthy**

Run: `aws elbv2 describe-target-health --target-group-arn $(aws elbv2 describe-target-groups --names url-shortener-tg --query 'TargetGroups[0].TargetGroupArn' --output text) --query 'TargetHealthDescriptions[*].TargetHealth.State'`
Expected: `["healthy"]` (the nginx container passes `/health`, which proxies to the app).

- [ ] **Step 4: Hit the app through the ALB**

Run: `curl -fsS http://<alb_dns_name>/health`
Expected: `{"status":"ok"}` — proves the public ALB → nginx → app path works end to end.

- [ ] **Step 5: Smoke-test shortening through the public URL**

Run:
```bash
curl -fsS -X POST http://<alb_dns_name>/api/shorten \
  -H 'Content-Type: application/json' \
  -d '{"url":"https://example.com"}'
```
Expected: a JSON response containing a short code and a `short_url` whose host matches `BASE_URL` (the ALB DNS). Following that short URL with `curl -I` returns a `302` to `https://example.com`.

---

### Task 18: Document the infrastructure

Write `docs/INFRASTRUCTURE.md` so an engineer can apply, deploy, and tear down without reading every `.tf` file.

**Files:**
- Create: `docs/INFRASTRUCTURE.md`

- [ ] **Step 1: Create the doc**

```markdown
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

## One-time bootstrap

1. Create the Terraform state backend:
   `AWS_REGION=<region> STATE_BUCKET=<unique> ./infra/bootstrap.sh`
   then set the bucket/region in [`infra/versions.tf`](../infra/versions.tf).
2. Ensure the GitHub OIDC provider exists (account-global):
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
This removes everything **except** the state backend (S3 bucket + DynamoDB table from
`bootstrap.sh`), which you delete manually if no longer needed. `skip_final_snapshot` and
`deletion_protection = false` on RDS mean the database is destroyed without a final snapshot —
fine for a POC, change for anything real.

## Cost note

This POC uses the smallest classes (`db.t4g.micro`, `cache.t4g.micro`, Fargate 0.5 vCPU/1GB,
one NAT gateway). The NAT gateway and ALB are the main always-on costs.
```

- [ ] **Step 2: Verify the referenced files exist**

Run: `for f in infra/versions.tf infra/terraform.tfvars.example frontend/nginx.prod.conf .github/workflows/ci-cd.yml; do test -f "$f" && echo "OK $f" || echo "MISSING $f"; done`
Expected: `OK` for every file.

- [ ] **Step 3: Commit**

```bash
git add docs/INFRASTRUCTURE.md
git commit -m "docs: document AWS Terraform infrastructure and deploy"
```

---

## Self-Review

**Spec coverage** (Terraform for AWS, managed serverless containers, managed Postgres/Redis, wire CI deploy):
- AWS provider/region/state → Tasks 0, 1, 3. ✓
- Managed serverless containers (ECS Fargate) → Task 12 (cluster, task def, service). ✓
- Two-container topology matching the nginx→app proxy → Tasks 12 + 14 (prod nginx config). ✓
- Managed Postgres (RDS 16) → Task 7. ✓
- Managed Redis (ElastiCache 7) → Task 8. ✓
- Public entrypoint (ALB) with `/health` checks → Task 10. ✓
- Image registry the task can pull from (ECR, IAM-native) → Task 6. ✓
- The `.env` contract (4 keys) in SSM, injected to the app → Tasks 9, 12. ✓
- Least-privilege networking → Tasks 4, 5. ✓
- IAM incl. keyless CI auth (OIDC) → Task 11. ✓
- Wire CI to push to ECR + real ECS deploy → Task 16; verified end-to-end → Task 17. ✓
- Networking/Dockerfile changes needed to deploy (prod nginx) → Task 14. ✓
- Apply + teardown + docs → Tasks 15, 18. ✓

**Placeholder scan:** No "TBD"/"add error handling"/"write tests for the above". The only literal `REPLACE_WITH_*` tokens are intentional, operator-filled values (state bucket, region, secrets, repo) — each has an exact step (Tasks 1, 15) telling the operator what to put there. Every `.tf`/YAML/nginx step contains complete content.

**Type/name consistency:**
- `var.project_name` (default `url-shortener`) drives every resource name; ECS service name `${project_name}-svc` and cluster `${project_name}-cluster` are referenced identically in `outputs.tf` (Task 13), the CI deploy job (Task 16), and verification (Task 17). ✓
- The five SSM parameter resources (`database_url`, `alembic_database_url`, `redis_url`, `base_url`, `jwt_secret`) declared in Task 9 are referenced by the same names in the execution-role policy (Task 11) and the task definition `secrets` (Task 12). ✓
- Container names `app` and `frontend` are consistent across the task definition (Task 12), the service `load_balancer.container_name = "frontend"` (Task 12), and the dependsOn. ✓
- Target group name `url-shortener-tg` (Task 10) matches the verification lookup (Task 17). ✓
- ECR repo URLs (`ecr_app_repository_url`, `ecr_frontend_repository_url`) flow from Task 6 → outputs (Task 13) → CI vars `ECR_APP_REPO`/`ECR_FRONTEND_REPO` (Task 16). ✓
- The build arg `NGINX_CONF` is defined in the Dockerfile (Task 14) and passed identically in the CI frontend build (Task 16). ✓
- `JWT_SECRET` insecure default `dev-secret-change-me` rejected by the `jwt_secret` variable validation (Task 2), matching `app/core/config.py`. ✓
- Async vs sync DB driver: runtime `DATABASE_URL` uses `asyncpg` (matches `app/core/config.py`), alembic uses `psycopg2` via `ALEMBIC_DATABASE_URL` (matches the app `Dockerfile` CMD) — assembled in Task 9, injected in Task 12. ✓
```
