# Terraform AWS EKS Deployment Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the ECS-based `infra/` Terraform with an AWS EKS (managed node groups) deployment that runs the url-shortener web, flush, and frontend workloads via a Helm chart, fronted by an ALB Ingress with ACM TLS, deployed by a reworked GitHub Actions pipeline.

**Architecture:** A single Terraform root module in `infra/` provisions a VPC (reused from the ECS module nearly verbatim), an EKS cluster with one managed node group in private subnets, RDS PostgreSQL 16 and ElastiCache Redis 7.1 (reused), ECR repos, SSM SecureString secrets, the AWS Load Balancer Controller and External Secrets Operator (via Helm provider), and a GitHub OIDC deploy role. Application workloads ship as a Helm chart in `deploy/chart/`: a `web` Deployment (uvicorn), a `flush` Deployment (5s in-process loop), a `frontend` Deployment running app+nginx as a two-container pod (so `frontend/nginx.prod.conf`'s `127.0.0.1:8000` upstream works unchanged), a migrate Job as a Helm pre-upgrade hook, Services, and an ALB Ingress. CI builds two images to ECR tagged by git SHA and runs `helm upgrade --install`.

**Tech Stack:** Terraform >= 1.10.0, AWS provider ~> 5.0, `terraform-aws-modules/eks/aws` ~> 20.0, Helm 3, External Secrets Operator, AWS Load Balancer Controller, GitHub Actions with OIDC, Python 3.12 / FastAPI / uvicorn app, React/nginx frontend. Region `ap-south-1`.

---

## Corrections applied during execution

The plan was executed end-to-end via subagent-driven development. Four corrections were made to the task snippets below where the original plan was wrong or fragile; the shipped code reflects the corrected forms:

1. **Task 1 — `required_version` is `>= 1.10.0`, not `>= 1.7.0`.** The S3 backend `use_lockfile` argument is a Terraform 1.10 feature; the looser constraint would let `terraform init` error on 1.7–1.9. Also broadened `infra/.gitignore` to ignore `*.tfvars` (except `!*.tfvars.example`) rather than only `terraform.tfvars`.
2. **Task 3 sequencing — stale ECS `outputs.tf` must be neutralized before `validate` passes.** Removing the ECS files left `outputs.tf` referencing deleted resources; it was stubbed early and fully rewritten in Task 8. (Task 8's `iam.tf` also retains `data "aws_caller_identity" "current" {}` because `irsa.tf` depends on it.)
3. **Task 8 — the GitHub OIDC provider is a `data` lookup, not a `resource`.** The provider is account-wide and already exists (the prior Lambda OIDC setup created it); creating it as a resource fails `apply` with `EntityAlreadyExists`. The `data "tls_certificate"`/thumbprint is therefore unnecessary and was dropped.
4. **Task 14 — first-install ordering fix (deterministic, not a "race").** Helm runs all pre-install hooks before ordinary resources, so the migrate Job's `url-shortener-config` secret would never exist on a clean install. Fix: the SecretStore + ExternalSecret are themselves `pre-install,pre-upgrade` hooks at `hook-weight: "-5"` (before the migrate Job at `"0"`), and the migrate Job has an `initContainer` that polls (with an `optional: true` secretRef) until the secret is materialized by External Secrets.

Accepted POC tradeoffs (noted, not changed): public EKS API endpoint, deploy role granted `AmazonEKSClusterAdminPolicy`, `kms:Decrypt` on `*`, single NAT gateway, single-node Redis.

---

## Context the engineer needs

- The current `infra/` (ECS) and `infra-lambda/` dirs are **tracked in git but deleted in the working tree**. This plan **recreates `infra/` from scratch** for EKS. Recover any ECS file for reference with `git show HEAD:infra/<file>`.
- The app listens on **port 8000** (uvicorn `app.main:app`), health endpoint **`GET /health`** returns `{"status":"ok"}` (see `app/main.py:55`).
- Two DB drivers: runtime uses **asyncpg** (`DATABASE_URL` = `postgresql+asyncpg://...`), Alembic uses **psycopg2** (`ALEMBIC_DATABASE_URL` = `postgresql+psycopg2://...`).
- Required app env: `DATABASE_URL`, `ALEMBIC_DATABASE_URL`, `REDIS_URL`, `BASE_URL`, `JWT_SECRET`, `ENVIRONMENT`, `RUN_BACKGROUND_FLUSH` (1 for flush pod, 0 for web pod), `SCREENING_FAIL_OPEN`.
- The flush loop is the **same image** as web; it's just run with `RUN_BACKGROUND_FLUSH=1` and no inbound traffic. Web runs with `RUN_BACKGROUND_FLUSH=0`.
- Migrations: `alembic upgrade head` with `ALEMBIC_DATABASE_URL` set. Run once per release as a **Helm pre-upgrade/pre-install hook Job**, not on web startup.
- Frontend `nginx.prod.conf` proxies `/api/`, `/health`, and `@backend` to **`127.0.0.1:8000`** — so the frontend pod must co-locate the app container (sidecar) in the same pod. Build the frontend image with `--build-arg NGINX_CONF=nginx.prod.conf`.
- Existing CI: `.github/workflows/ci-cd.yml`. Keep `test`/`security`/`sonarqube` jobs untouched; rework `build` + `deploy`.
- Naming convention from ECS module: prefix all resources with `var.project_name` (default `url-shortener`).

**Prerequisites assumed installed for local validation:** `terraform`, `aws` CLI (authenticated), `helm`, `kubectl`, `docker`.

---

## File Structure

**Terraform (`infra/`, recreated for EKS):**
- `versions.tf` — terraform/provider version pins + S3 backend block
- `providers.tf` — aws, kubernetes, helm providers (helm/k8s configured against the EKS cluster)
- `variables.tf` — input variables
- `network.tf` — VPC/subnets/NAT (reused from ECS verbatim, plus EKS subnet tags)
- `eks.tf` — EKS cluster + managed node group (via module)
- `database.tf` — RDS PostgreSQL 16
- `redis.tf` — ElastiCache Redis 7.1
- `security.tf` — security groups for RDS/Redis allowing the node group SG
- `ecr.tf` — `*-app` and `*-frontend` ECR repos
- `secrets.tf` — SSM SecureString parameters
- `irsa.tf` — IAM roles for service accounts (External Secrets, LB Controller) + the app's SSM-read IRSA role
- `addons.tf` — AWS Load Balancer Controller + External Secrets Operator via Helm provider
- `iam.tf` — GitHub OIDC deploy role
- `outputs.tf` — cluster name, ECR URLs, endpoints, deploy role ARN
- `terraform.tfvars.example`
- `.gitignore`, `bootstrap.sh` (reused)

**Helm chart (`deploy/chart/`):**
- `Chart.yaml`, `values.yaml`
- `templates/_helpers.tpl`
- `templates/serviceaccount.yaml` — SA annotated with the app IRSA role
- `templates/externalsecret.yaml` — pulls SSM params into a K8s Secret
- `templates/web-deployment.yaml`, `templates/web-service.yaml`
- `templates/flush-deployment.yaml`
- `templates/frontend-deployment.yaml` (app + nginx sidecar), `templates/frontend-service.yaml`
- `templates/migrate-job.yaml` (pre-upgrade hook)
- `templates/ingress.yaml`

**CI/CD:**
- `.github/workflows/ci-cd.yml` — reworked `build` + `deploy` jobs

---

## Task 1: Recreate Terraform versions, providers, and variables

**Files:**
- Create: `infra/versions.tf`
- Create: `infra/providers.tf`
- Create: `infra/variables.tf`
- Create: `infra/.gitignore`

- [ ] **Step 1: Write `infra/.gitignore`**

```gitignore
.terraform/
*.tfstate
*.tfstate.*
terraform.tfvars
.terraform.lock.hcl
```

- [ ] **Step 2: Write `infra/versions.tf`**

```hcl
terraform {
  required_version = ">= 1.7.0"

  required_providers {
    aws        = { source = "hashicorp/aws", version = "~> 5.0" }
    kubernetes = { source = "hashicorp/kubernetes", version = "~> 2.30" }
    helm       = { source = "hashicorp/helm", version = "~> 2.13" }
    tls        = { source = "hashicorp/tls", version = "~> 4.0" }
  }

  # Remote state in S3 (native lockfile, no DynamoDB). Run infra/bootstrap.sh once,
  # then fill bucket/region below and `terraform init -migrate-state`.
  backend "s3" {
    bucket       = "REPLACE_WITH_STATE_BUCKET"
    key          = "eks.tfstate"
    region       = "ap-south-1"
    use_lockfile = true
    encrypt      = true
  }
}
```

- [ ] **Step 3: Write `infra/providers.tf`**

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

data "aws_availability_zones" "available" {
  state = "available"
}

# Kubernetes + Helm providers target the EKS cluster created in eks.tf.
# Uses a short-lived token from the AWS provider's auth.
data "aws_eks_cluster_auth" "main" {
  name = module.eks.cluster_name
}

provider "kubernetes" {
  host                   = module.eks.cluster_endpoint
  cluster_ca_certificate = base64decode(module.eks.cluster_certificate_authority_data)
  token                  = data.aws_eks_cluster_auth.main.token
}

provider "helm" {
  kubernetes {
    host                   = module.eks.cluster_endpoint
    cluster_ca_certificate = base64decode(module.eks.cluster_certificate_authority_data)
    token                  = data.aws_eks_cluster_auth.main.token
  }
}
```

- [ ] **Step 4: Write `infra/variables.tf`**

```hcl
variable "aws_region" {
  type    = string
  default = "ap-south-1"
}

variable "project_name" {
  type    = string
  default = "url-shortener"
}

variable "vpc_cidr" {
  type    = string
  default = "10.20.0.0/16"
}

variable "az_count" {
  type    = number
  default = 2
}

variable "cluster_version" {
  type    = string
  default = "1.30"
}

variable "node_instance_type" {
  type    = string
  default = "t3.medium"
}

variable "node_desired_size" {
  type    = number
  default = 2
}

variable "node_min_size" {
  type    = number
  default = 1
}

variable "node_max_size" {
  type    = number
  default = 3
}

variable "db_instance_class" {
  type    = string
  default = "db.t4g.micro"
}

variable "db_name" {
  type    = string
  default = "urlshortener"
}

variable "db_username" {
  type    = string
  default = "appuser"
}

variable "db_password" {
  type      = string
  sensitive = true
}

variable "redis_node_type" {
  type    = string
  default = "cache.t4g.micro"
}

variable "base_url" {
  type = string
}

variable "jwt_secret" {
  type      = string
  sensitive = true

  validation {
    condition     = length(var.jwt_secret) >= 16 && var.jwt_secret != "dev-secret-change-me"
    error_message = "jwt_secret must be at least 16 chars and not the dev default."
  }
}

variable "github_repo" {
  type        = string
  description = "owner/repo, scopes the OIDC deploy role."
}

variable "acm_certificate_arn" {
  type        = string
  description = "ACM cert ARN in aws_region for the ALB HTTPS listener. Empty string = HTTP only."
  default     = ""
}
```

- [ ] **Step 5: Validate formatting**

Run: `cd infra && terraform fmt -check`
Expected: no output, exit 0. (Do NOT run `terraform init` yet — `module.eks` is not defined until Task 3, so init/validate will fail.)

- [ ] **Step 6: Commit**

```bash
git add infra/.gitignore infra/versions.tf infra/providers.tf infra/variables.tf
git commit -m "infra: EKS terraform skeleton (versions, providers, variables)"
```

---

## Task 2: Recreate network with EKS subnet tags

**Files:**
- Create: `infra/network.tf`

The VPC/subnet/NAT layout is reused from the ECS module verbatim, **plus** the subnet tags that the AWS Load Balancer Controller and EKS require for subnet auto-discovery.

- [ ] **Step 1: Write `infra/network.tf`**

```hcl
locals {
  azs = slice(data.aws_availability_zones.available.names, 0, var.az_count)
  # EKS/LB-controller discover subnets by cluster ownership tag.
  cluster_name = "${var.project_name}-eks"
}

resource "aws_vpc" "main" {
  cidr_block           = var.vpc_cidr
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = { Name = "${var.project_name}-vpc" }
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

  tags = {
    Name                                          = "${var.project_name}-public-${count.index}"
    "kubernetes.io/role/elb"                      = "1"
    "kubernetes.io/cluster/${local.cluster_name}" = "shared"
  }
}

resource "aws_subnet" "private" {
  count             = var.az_count
  vpc_id            = aws_vpc.main.id
  cidr_block        = cidrsubnet(var.vpc_cidr, 8, count.index + var.az_count)
  availability_zone = local.azs[count.index]

  tags = {
    Name                                          = "${var.project_name}-private-${count.index}"
    "kubernetes.io/role/internal-elb"             = "1"
    "kubernetes.io/cluster/${local.cluster_name}" = "shared"
  }
}

resource "aws_eip" "nat" {
  domain = "vpc"
  tags   = { Name = "${var.project_name}-nat-eip" }
}

resource "aws_nat_gateway" "main" {
  allocation_id = aws_eip.nat.id
  subnet_id     = aws_subnet.public[0].id
  depends_on    = [aws_internet_gateway.main]
  tags          = { Name = "${var.project_name}-nat" }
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

- [ ] **Step 2: Validate formatting**

Run: `cd infra && terraform fmt -check`
Expected: exit 0.

- [ ] **Step 3: Commit**

```bash
git add infra/network.tf
git commit -m "infra: VPC with EKS/LB-controller subnet discovery tags"
```

---

## Task 3: EKS cluster and managed node group

**Files:**
- Create: `infra/eks.tf`

- [ ] **Step 1: Write `infra/eks.tf`**

```hcl
module "eks" {
  source  = "terraform-aws-modules/eks/aws"
  version = "~> 20.0"

  cluster_name    = local.cluster_name
  cluster_version = var.cluster_version

  cluster_endpoint_public_access = true

  vpc_id     = aws_vpc.main.id
  subnet_ids = aws_subnet.private[*].id

  # IRSA (OIDC provider) is required for External Secrets + LB Controller.
  enable_irsa = true

  eks_managed_node_groups = {
    default = {
      instance_types = [var.node_instance_type]
      desired_size   = var.node_desired_size
      min_size       = var.node_min_size
      max_size       = var.node_max_size
      subnet_ids     = aws_subnet.private[*].id
    }
  }

  # Let the Terraform identity administer the cluster after creation.
  enable_cluster_creator_admin_permissions = true

  tags = { Project = var.project_name }
}
```

- [ ] **Step 2: Init and validate**

Run: `cd infra && terraform init -backend=false && terraform validate`
Expected: "Success! The configuration is valid." (`-backend=false` skips needing the real S3 bucket during validation.)

- [ ] **Step 3: Commit**

```bash
git add infra/eks.tf
git commit -m "infra: EKS cluster with managed node group and IRSA"
```

---

## Task 4: RDS, Redis, security groups, ECR

**Files:**
- Create: `infra/security.tf`
- Create: `infra/database.tf`
- Create: `infra/redis.tf`
- Create: `infra/ecr.tf`

- [ ] **Step 1: Write `infra/security.tf`**

The EKS module creates a node security group exposed as `module.eks.node_security_group_id`. RDS and Redis allow ingress only from it.

```hcl
resource "aws_security_group" "rds" {
  name_prefix = "${var.project_name}-rds-"
  vpc_id      = aws_vpc.main.id

  ingress {
    description     = "Postgres from EKS nodes"
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [module.eks.node_security_group_id]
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
  name_prefix = "${var.project_name}-redis-"
  vpc_id      = aws_vpc.main.id

  ingress {
    description     = "Redis from EKS nodes"
    from_port       = 6379
    to_port         = 6379
    protocol        = "tcp"
    security_groups = [module.eks.node_security_group_id]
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

- [ ] **Step 2: Write `infra/database.tf`**

```hcl
resource "aws_db_subnet_group" "main" {
  name       = "${var.project_name}-db-subnets"
  subnet_ids = aws_subnet.private[*].id
  tags       = { Name = "${var.project_name}-db-subnets" }
}

resource "aws_db_instance" "main" {
  identifier                  = "${var.project_name}-db"
  engine                      = "postgres"
  engine_version              = "16"
  instance_class              = var.db_instance_class
  allocated_storage           = 20
  max_allocated_storage       = 100
  storage_type                = "gp3"
  storage_encrypted           = true
  db_name                     = var.db_name
  username                    = var.db_username
  password                    = var.db_password
  db_subnet_group_name        = aws_db_subnet_group.main.name
  vpc_security_group_ids      = [aws_security_group.rds.id]
  backup_retention_period     = 7
  skip_final_snapshot         = true
  apply_immediately           = true
  allow_major_version_upgrade = false
}
```

- [ ] **Step 3: Write `infra/redis.tf`**

```hcl
resource "aws_elasticache_subnet_group" "main" {
  name       = "${var.project_name}-redis-subnets"
  subnet_ids = aws_subnet.private[*].id
}

resource "aws_elasticache_replication_group" "main" {
  replication_group_id       = "${var.project_name}-redis"
  description                = "${var.project_name} redis"
  engine                     = "redis"
  engine_version             = "7.1"
  node_type                  = var.redis_node_type
  num_cache_clusters         = 1
  port                       = 6379
  subnet_group_name          = aws_elasticache_subnet_group.main.name
  security_group_ids         = [aws_security_group.redis.id]
  at_rest_encryption_enabled = true
  automatic_failover_enabled = false
}
```

- [ ] **Step 4: Write `infra/ecr.tf`**

```hcl
locals {
  ecr_repos = {
    app      = "${var.project_name}-app"
    frontend = "${var.project_name}-frontend"
  }
}

resource "aws_ecr_repository" "this" {
  for_each             = local.ecr_repos
  name                 = each.value
  image_tag_mutability = "MUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "aws_ecr_lifecycle_policy" "this" {
  for_each   = aws_ecr_repository.this
  repository = each.value.name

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

- [ ] **Step 5: Validate**

Run: `cd infra && terraform validate`
Expected: "Success! The configuration is valid."

- [ ] **Step 6: Commit**

```bash
git add infra/security.tf infra/database.tf infra/redis.tf infra/ecr.tf
git commit -m "infra: RDS, Redis, security groups, ECR repos for EKS"
```

---

## Task 5: SSM secrets

**Files:**
- Create: `infra/secrets.tf`

- [ ] **Step 1: Write `infra/secrets.tf`**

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

- [ ] **Step 2: Validate**

Run: `cd infra && terraform validate`
Expected: "Success! The configuration is valid."

- [ ] **Step 3: Commit**

```bash
git add infra/secrets.tf
git commit -m "infra: SSM SecureString parameters for app config"
```

---

## Task 6: IRSA roles for External Secrets and the app

**Files:**
- Create: `infra/irsa.tf`

The app's Helm ServiceAccount and the External Secrets controller both need IAM permission to read the project's SSM parameters. We grant SSM read to an IRSA role bound to the chart's ServiceAccount (`<project>-app` SA in the `url-shortener` namespace).

- [ ] **Step 1: Write `infra/irsa.tf`**

```hcl
data "aws_caller_identity" "current" {}

locals {
  app_namespace       = var.project_name
  app_service_account = "${var.project_name}-app"
  ssm_param_arn_glob  = "arn:aws:ssm:${var.aws_region}:${data.aws_caller_identity.current.account_id}:parameter/${var.project_name}/*"
}

# Policy: read this project's SSM parameters (and decrypt SecureStrings).
data "aws_iam_policy_document" "ssm_read" {
  statement {
    actions   = ["ssm:GetParameter", "ssm:GetParameters", "ssm:GetParametersByPath"]
    resources = [local.ssm_param_arn_glob]
  }
  statement {
    actions   = ["kms:Decrypt"]
    resources = ["*"]
  }
}

resource "aws_iam_policy" "ssm_read" {
  name   = "${var.project_name}-ssm-read"
  policy = data.aws_iam_policy_document.ssm_read.json
}

# IRSA role assumable by the app ServiceAccount via the cluster OIDC provider.
module "app_irsa" {
  source  = "terraform-aws-modules/iam/aws//modules/iam-role-for-service-accounts-eks"
  version = "~> 5.0"

  role_name = "${var.project_name}-app-irsa"

  oidc_providers = {
    main = {
      provider_arn               = module.eks.oidc_provider_arn
      namespace_service_accounts = ["${local.app_namespace}:${local.app_service_account}"]
    }
  }
}

resource "aws_iam_role_policy_attachment" "app_ssm" {
  role       = module.app_irsa.iam_role_name
  policy_arn = aws_iam_policy.ssm_read.arn
}
```

- [ ] **Step 2: Validate**

Run: `cd infra && terraform validate`
Expected: "Success! The configuration is valid."

- [ ] **Step 3: Commit**

```bash
git add infra/irsa.tf
git commit -m "infra: IRSA role granting the app SA read access to SSM params"
```

---

## Task 7: Cluster add-ons (LB Controller + External Secrets) via Helm

**Files:**
- Create: `infra/addons.tf`

- [ ] **Step 1: Write `infra/addons.tf`**

```hcl
# --- AWS Load Balancer Controller (provisions the ALB for the Ingress) ---
module "lb_controller_irsa" {
  source  = "terraform-aws-modules/iam/aws//modules/iam-role-for-service-accounts-eks"
  version = "~> 5.0"

  role_name                              = "${var.project_name}-lb-controller"
  attach_load_balancer_controller_policy = true

  oidc_providers = {
    main = {
      provider_arn               = module.eks.oidc_provider_arn
      namespace_service_accounts = ["kube-system:aws-load-balancer-controller"]
    }
  }
}

resource "helm_release" "lb_controller" {
  name       = "aws-load-balancer-controller"
  repository = "https://aws.github.io/eks-charts"
  chart      = "aws-load-balancer-controller"
  namespace  = "kube-system"
  version    = "1.8.1"

  set {
    name  = "clusterName"
    value = module.eks.cluster_name
  }
  set {
    name  = "serviceAccount.create"
    value = "true"
  }
  set {
    name  = "serviceAccount.name"
    value = "aws-load-balancer-controller"
  }
  set {
    name  = "serviceAccount.annotations.eks\\.amazonaws\\.com/role-arn"
    value = module.lb_controller_irsa.iam_role_arn
  }
  set {
    name  = "region"
    value = var.aws_region
  }
  set {
    name  = "vpcId"
    value = aws_vpc.main.id
  }

  depends_on = [module.eks]
}

# --- External Secrets Operator (syncs SSM -> K8s Secret) ---
resource "helm_release" "external_secrets" {
  name             = "external-secrets"
  repository       = "https://charts.external-secrets.io"
  chart            = "external-secrets"
  namespace        = "external-secrets"
  create_namespace = true
  version          = "0.9.19"

  set {
    name  = "installCRDs"
    value = "true"
  }

  depends_on = [module.eks]
}
```

- [ ] **Step 2: Validate**

Run: `cd infra && terraform validate`
Expected: "Success! The configuration is valid."

- [ ] **Step 3: Commit**

```bash
git add infra/addons.tf
git commit -m "infra: install AWS LB Controller and External Secrets Operator"
```

---

## Task 8: GitHub OIDC deploy role and outputs

**Files:**
- Create: `infra/iam.tf`
- Create: `infra/outputs.tf`
- Create: `infra/terraform.tfvars.example`

The deploy role must: push to ECR, and run `eks update-kubeconfig` + helm/kubectl (i.e. authenticate to the cluster). We grant ECR push and add the role as an EKS access entry with admin policy.

- [ ] **Step 1: Write `infra/iam.tf`**

```hcl
# GitHub Actions OIDC provider (one per account; create if absent).
data "tls_certificate" "github" {
  url = "https://token.actions.githubusercontent.com/.well-known/openid-configuration"
}

resource "aws_iam_openid_connect_provider" "github" {
  url             = "https://token.actions.githubusercontent.com"
  client_id_list  = ["sts.amazonaws.com"]
  thumbprint_list = [data.tls_certificate.github.certificates[0].sha1_fingerprint]
}

data "aws_iam_policy_document" "deploy_assume" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github.arn]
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

resource "aws_iam_role" "deploy" {
  name               = "${var.project_name}-gha-deploy"
  assume_role_policy = data.aws_iam_policy_document.deploy_assume.json
}

data "aws_iam_policy_document" "deploy_perms" {
  statement {
    sid       = "EcrAuth"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }
  statement {
    sid = "EcrPush"
    actions = [
      "ecr:BatchCheckLayerAvailability", "ecr:CompleteLayerUpload",
      "ecr:InitiateLayerUpload", "ecr:PutImage", "ecr:UploadLayerPart",
      "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer",
    ]
    resources = [for r in aws_ecr_repository.this : r.arn]
  }
  statement {
    sid       = "EksDescribe"
    actions   = ["eks:DescribeCluster"]
    resources = [module.eks.cluster_arn]
  }
}

resource "aws_iam_role_policy" "deploy" {
  name   = "${var.project_name}-gha-deploy"
  role   = aws_iam_role.deploy.id
  policy = data.aws_iam_policy_document.deploy_perms.json
}

# Grant the deploy role admin on the cluster so helm/kubectl work.
resource "aws_eks_access_entry" "deploy" {
  cluster_name  = module.eks.cluster_name
  principal_arn = aws_iam_role.deploy.arn
  type          = "STANDARD"
}

resource "aws_eks_access_policy_association" "deploy" {
  cluster_name  = module.eks.cluster_name
  principal_arn = aws_iam_role.deploy.arn
  policy_arn    = "arn:aws:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy"
  access_scope {
    type = "cluster"
  }
}
```

- [ ] **Step 2: Write `infra/outputs.tf`**

```hcl
output "cluster_name" {
  value = module.eks.cluster_name
}

output "cluster_endpoint" {
  value = module.eks.cluster_endpoint
}

output "ecr_app_url" {
  value = aws_ecr_repository.this["app"].repository_url
}

output "ecr_frontend_url" {
  value = aws_ecr_repository.this["frontend"].repository_url
}

output "rds_endpoint" {
  value = aws_db_instance.main.address
}

output "redis_endpoint" {
  value = aws_elasticache_replication_group.main.primary_endpoint_address
}

output "app_irsa_role_arn" {
  value = module.app_irsa.iam_role_arn
}

output "github_deploy_role_arn" {
  value = aws_iam_role.deploy.arn
}
```

- [ ] **Step 3: Write `infra/terraform.tfvars.example`**

```hcl
aws_region   = "ap-south-1"
project_name = "url-shortener"

db_password = "REPLACE_WITH_STRONG_DB_PASSWORD"
jwt_secret  = "REPLACE_WITH_LONG_RANDOM_STRING_AT_LEAST_16_CHARS"
base_url    = "https://REPLACE_WITH_DOMAIN_OR_ALB_DNS"
github_repo = "REPLACE_WITH_OWNER/REPO"

# Optional: ACM cert ARN for HTTPS. Leave "" for HTTP-only.
acm_certificate_arn = ""
```

- [ ] **Step 4: Validate**

Run: `cd infra && terraform validate`
Expected: "Success! The configuration is valid."

- [ ] **Step 5: Commit**

```bash
git add infra/iam.tf infra/outputs.tf infra/terraform.tfvars.example
git commit -m "infra: GitHub OIDC deploy role with ECR push + EKS admin, outputs"
```

---

## Task 9: Helm chart scaffolding (Chart, values, helpers, ServiceAccount)

**Files:**
- Create: `deploy/chart/Chart.yaml`
- Create: `deploy/chart/values.yaml`
- Create: `deploy/chart/templates/_helpers.tpl`
- Create: `deploy/chart/templates/serviceaccount.yaml`

- [ ] **Step 1: Write `deploy/chart/Chart.yaml`**

```yaml
apiVersion: v2
name: url-shortener
description: URL shortener web, flush, and frontend workloads
type: application
version: 0.1.0
appVersion: "1.0.0"
```

- [ ] **Step 2: Write `deploy/chart/values.yaml`**

```yaml
projectName: url-shortener
namespace: url-shortener

image:
  appRepository: ""       # e.g. 123.dkr.ecr.ap-south-1.amazonaws.com/url-shortener-app
  frontendRepository: ""  # e.g. 123.dkr.ecr.ap-south-1.amazonaws.com/url-shortener-frontend
  tag: latest
  pullPolicy: IfNotPresent

serviceAccount:
  # Set to the app_irsa_role_arn terraform output.
  roleArn: ""

env:
  ENVIRONMENT: production
  SCREENING_FAIL_OPEN: "false"

externalSecrets:
  region: ap-south-1
  # SSM parameter paths (created by infra/secrets.tf).
  paramPrefix: /url-shortener

ingress:
  host: ""                # optional; empty = match all hosts
  certificateArn: ""      # ACM cert ARN; empty = HTTP only

web:
  replicas: 2
flush:
  replicas: 1
frontend:
  replicas: 2
```

- [ ] **Step 3: Write `deploy/chart/templates/_helpers.tpl`**

```yaml
{{- define "us.name" -}}
{{- .Values.projectName -}}
{{- end -}}

{{- define "us.serviceAccountName" -}}
{{- printf "%s-app" .Values.projectName -}}
{{- end -}}

{{- define "us.appImage" -}}
{{- printf "%s:%s" .Values.image.appRepository .Values.image.tag -}}
{{- end -}}

{{- define "us.frontendImage" -}}
{{- printf "%s:%s" .Values.image.frontendRepository .Values.image.tag -}}
{{- end -}}
```

- [ ] **Step 4: Write `deploy/chart/templates/serviceaccount.yaml`**

The SA name MUST equal `<project>-app` to match the IRSA trust policy in Task 6.

```yaml
apiVersion: v1
kind: ServiceAccount
metadata:
  name: {{ include "us.serviceAccountName" . }}
  namespace: {{ .Values.namespace }}
  annotations:
    eks.amazonaws.com/role-arn: {{ .Values.serviceAccount.roleArn | quote }}
```

- [ ] **Step 5: Lint the chart**

Run: `helm lint deploy/chart --set image.appRepository=x --set image.frontendRepository=y`
Expected: "1 chart(s) linted, 0 chart(s) failed".

- [ ] **Step 6: Commit**

```bash
git add deploy/chart/Chart.yaml deploy/chart/values.yaml deploy/chart/templates/_helpers.tpl deploy/chart/templates/serviceaccount.yaml
git commit -m "deploy: Helm chart scaffold (Chart, values, helpers, ServiceAccount)"
```

---

## Task 10: External Secret → K8s Secret

**Files:**
- Create: `deploy/chart/templates/externalsecret.yaml`

This creates a `ClusterSecretStore` pointing at AWS SSM (using the app IRSA via the controller) and an `ExternalSecret` that materializes a K8s Secret named `<project>-config` with the five app config keys.

- [ ] **Step 1: Write `deploy/chart/templates/externalsecret.yaml`**

```yaml
apiVersion: external-secrets.io/v1beta1
kind: SecretStore
metadata:
  name: {{ .Values.projectName }}-ssm
  namespace: {{ .Values.namespace }}
spec:
  provider:
    aws:
      service: ParameterStore
      region: {{ .Values.externalSecrets.region }}
      auth:
        jwt:
          serviceAccountRef:
            name: {{ include "us.serviceAccountName" . }}
---
apiVersion: external-secrets.io/v1beta1
kind: ExternalSecret
metadata:
  name: {{ .Values.projectName }}-config
  namespace: {{ .Values.namespace }}
spec:
  refreshInterval: 1m
  secretStoreRef:
    name: {{ .Values.projectName }}-ssm
    kind: SecretStore
  target:
    name: {{ .Values.projectName }}-config
    creationPolicy: Owner
  data:
    - secretKey: DATABASE_URL
      remoteRef:
        key: {{ .Values.externalSecrets.paramPrefix }}/DATABASE_URL
    - secretKey: ALEMBIC_DATABASE_URL
      remoteRef:
        key: {{ .Values.externalSecrets.paramPrefix }}/ALEMBIC_DATABASE_URL
    - secretKey: REDIS_URL
      remoteRef:
        key: {{ .Values.externalSecrets.paramPrefix }}/REDIS_URL
    - secretKey: BASE_URL
      remoteRef:
        key: {{ .Values.externalSecrets.paramPrefix }}/BASE_URL
    - secretKey: JWT_SECRET
      remoteRef:
        key: {{ .Values.externalSecrets.paramPrefix }}/JWT_SECRET
```

- [ ] **Step 2: Render-check the template**

Run: `helm template deploy/chart --set image.appRepository=x --set image.frontendRepository=y --show-only templates/externalsecret.yaml`
Expected: YAML printed with `kind: SecretStore` and `kind: ExternalSecret`, no template errors.

- [ ] **Step 3: Commit**

```bash
git add deploy/chart/templates/externalsecret.yaml
git commit -m "deploy: ExternalSecret syncing SSM params into url-shortener-config"
```

---

## Task 11: web Deployment + Service

**Files:**
- Create: `deploy/chart/templates/web-deployment.yaml`
- Create: `deploy/chart/templates/web-service.yaml`

The web pod runs the app image with `RUN_BACKGROUND_FLUSH=0`, secrets from `<project>-config`, liveness/readiness on `/health`.

- [ ] **Step 1: Write `deploy/chart/templates/web-deployment.yaml`**

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: {{ .Values.projectName }}-web
  namespace: {{ .Values.namespace }}
spec:
  replicas: {{ .Values.web.replicas }}
  selector:
    matchLabels:
      app: {{ .Values.projectName }}-web
  template:
    metadata:
      labels:
        app: {{ .Values.projectName }}-web
    spec:
      serviceAccountName: {{ include "us.serviceAccountName" . }}
      containers:
        - name: web
          image: {{ include "us.appImage" . }}
          imagePullPolicy: {{ .Values.image.pullPolicy }}
          command: ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
          ports:
            - containerPort: 8000
          env:
            - name: RUN_BACKGROUND_FLUSH
              value: "0"
            - name: ENVIRONMENT
              value: {{ .Values.env.ENVIRONMENT | quote }}
            - name: SCREENING_FAIL_OPEN
              value: {{ .Values.env.SCREENING_FAIL_OPEN | quote }}
          envFrom:
            - secretRef:
                name: {{ .Values.projectName }}-config
          readinessProbe:
            httpGet:
              path: /health
              port: 8000
            initialDelaySeconds: 5
            periodSeconds: 10
          livenessProbe:
            httpGet:
              path: /health
              port: 8000
            initialDelaySeconds: 15
            periodSeconds: 20
```

- [ ] **Step 2: Write `deploy/chart/templates/web-service.yaml`**

```yaml
apiVersion: v1
kind: Service
metadata:
  name: {{ .Values.projectName }}-web
  namespace: {{ .Values.namespace }}
spec:
  selector:
    app: {{ .Values.projectName }}-web
  ports:
    - port: 8000
      targetPort: 8000
  type: ClusterIP
```

- [ ] **Step 3: Render-check**

Run: `helm template deploy/chart --set image.appRepository=x --set image.frontendRepository=y --show-only templates/web-deployment.yaml`
Expected: Deployment YAML with `RUN_BACKGROUND_FLUSH` value `"0"` and `command: [uvicorn ...]`.

- [ ] **Step 4: Commit**

```bash
git add deploy/chart/templates/web-deployment.yaml deploy/chart/templates/web-service.yaml
git commit -m "deploy: web Deployment (uvicorn, flush off) and ClusterIP Service"
```

---

## Task 12: flush Deployment

**Files:**
- Create: `deploy/chart/templates/flush-deployment.yaml`

Same image as web, but runs the in-process flush loop (`RUN_BACKGROUND_FLUSH=1`) and serves no external traffic. The app starts the 5s flush loop in its lifespan when the flag is set, so we still run uvicorn (the lifespan runs the loop); no Service is needed.

- [ ] **Step 1: Write `deploy/chart/templates/flush-deployment.yaml`**

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: {{ .Values.projectName }}-flush
  namespace: {{ .Values.namespace }}
spec:
  replicas: {{ .Values.flush.replicas }}
  selector:
    matchLabels:
      app: {{ .Values.projectName }}-flush
  template:
    metadata:
      labels:
        app: {{ .Values.projectName }}-flush
    spec:
      serviceAccountName: {{ include "us.serviceAccountName" . }}
      containers:
        - name: flush
          image: {{ include "us.appImage" . }}
          imagePullPolicy: {{ .Values.image.pullPolicy }}
          command: ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
          env:
            - name: RUN_BACKGROUND_FLUSH
              value: "1"
            - name: ENVIRONMENT
              value: {{ .Values.env.ENVIRONMENT | quote }}
            - name: SCREENING_FAIL_OPEN
              value: {{ .Values.env.SCREENING_FAIL_OPEN | quote }}
          envFrom:
            - secretRef:
                name: {{ .Values.projectName }}-config
          readinessProbe:
            httpGet:
              path: /health
              port: 8000
            initialDelaySeconds: 5
            periodSeconds: 10
```

> **Note for executor:** keep `flush.replicas: 1`. The flush loop is not leader-elected; multiple replicas would double-count via concurrent `clicks:pending` reads. This is documented in `values.yaml`; do not raise it.

- [ ] **Step 2: Render-check**

Run: `helm template deploy/chart --set image.appRepository=x --set image.frontendRepository=y --show-only templates/flush-deployment.yaml`
Expected: Deployment with `RUN_BACKGROUND_FLUSH` value `"1"`.

- [ ] **Step 3: Commit**

```bash
git add deploy/chart/templates/flush-deployment.yaml
git commit -m "deploy: flush Deployment (single replica, in-process flush loop)"
```

---

## Task 13: frontend Deployment (nginx + app sidecar) + Service

**Files:**
- Create: `deploy/chart/templates/frontend-deployment.yaml`
- Create: `deploy/chart/templates/frontend-service.yaml`

`frontend/nginx.prod.conf` proxies to `127.0.0.1:8000`, so the frontend pod co-locates an app sidecar (`RUN_BACKGROUND_FLUSH=0`) in the same pod. The frontend image must be built with `--build-arg NGINX_CONF=nginx.prod.conf` (handled in CI, Task 16).

- [ ] **Step 1: Write `deploy/chart/templates/frontend-deployment.yaml`**

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: {{ .Values.projectName }}-frontend
  namespace: {{ .Values.namespace }}
spec:
  replicas: {{ .Values.frontend.replicas }}
  selector:
    matchLabels:
      app: {{ .Values.projectName }}-frontend
  template:
    metadata:
      labels:
        app: {{ .Values.projectName }}-frontend
    spec:
      serviceAccountName: {{ include "us.serviceAccountName" . }}
      containers:
        - name: nginx
          image: {{ include "us.frontendImage" . }}
          imagePullPolicy: {{ .Values.image.pullPolicy }}
          ports:
            - containerPort: 80
          readinessProbe:
            httpGet:
              path: /health
              port: 80
            initialDelaySeconds: 5
            periodSeconds: 10
        - name: app
          image: {{ include "us.appImage" . }}
          imagePullPolicy: {{ .Values.image.pullPolicy }}
          command: ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
          env:
            - name: RUN_BACKGROUND_FLUSH
              value: "0"
            - name: ENVIRONMENT
              value: {{ .Values.env.ENVIRONMENT | quote }}
            - name: SCREENING_FAIL_OPEN
              value: {{ .Values.env.SCREENING_FAIL_OPEN | quote }}
          envFrom:
            - secretRef:
                name: {{ .Values.projectName }}-config
```

- [ ] **Step 2: Write `deploy/chart/templates/frontend-service.yaml`**

```yaml
apiVersion: v1
kind: Service
metadata:
  name: {{ .Values.projectName }}-frontend
  namespace: {{ .Values.namespace }}
spec:
  selector:
    app: {{ .Values.projectName }}-frontend
  ports:
    - port: 80
      targetPort: 80
  type: ClusterIP
```

- [ ] **Step 3: Render-check**

Run: `helm template deploy/chart --set image.appRepository=x --set image.frontendRepository=y --show-only templates/frontend-deployment.yaml`
Expected: Deployment with two containers (`nginx`, `app`).

- [ ] **Step 4: Commit**

```bash
git add deploy/chart/templates/frontend-deployment.yaml deploy/chart/templates/frontend-service.yaml
git commit -m "deploy: frontend Deployment (nginx + app sidecar) and Service"
```

---

## Task 14: migrate Job as a Helm pre-upgrade hook

**Files:**
- Create: `deploy/chart/templates/migrate-job.yaml`

Runs `alembic upgrade head` with `ALEMBIC_DATABASE_URL` from the secret, before each install/upgrade. The release blocks until it succeeds.

- [ ] **Step 1: Write `deploy/chart/templates/migrate-job.yaml`**

```yaml
apiVersion: batch/v1
kind: Job
metadata:
  name: {{ .Values.projectName }}-migrate
  namespace: {{ .Values.namespace }}
  annotations:
    "helm.sh/hook": pre-install,pre-upgrade
    "helm.sh/hook-weight": "0"
    "helm.sh/hook-delete-policy": before-hook-creation,hook-succeeded
spec:
  backoffLimit: 1
  template:
    metadata:
      labels:
        app: {{ .Values.projectName }}-migrate
    spec:
      serviceAccountName: {{ include "us.serviceAccountName" . }}
      restartPolicy: Never
      containers:
        - name: migrate
          image: {{ include "us.appImage" . }}
          imagePullPolicy: {{ .Values.image.pullPolicy }}
          command: ["alembic", "upgrade", "head"]
          envFrom:
            - secretRef:
                name: {{ .Values.projectName }}-config
```

> **Note for executor:** Alembic reads `ALEMBIC_DATABASE_URL` (psycopg2) which is one of the keys in `<project>-config`. The hook depends on the ExternalSecret existing; ESO materializes the Secret continuously, but on a brand-new namespace the very first `helm install` may race the Secret. If the migrate Job fails to find the secret on first install, run `kubectl apply` of the ExternalSecret (or re-run `helm upgrade`) once ESO has synced. Document this in DEPLOYMENT.md (Task 17).

- [ ] **Step 2: Render-check**

Run: `helm template deploy/chart --set image.appRepository=x --set image.frontendRepository=y --show-only templates/migrate-job.yaml`
Expected: Job YAML with the `helm.sh/hook: pre-install,pre-upgrade` annotation and `command: [alembic, upgrade, head]`.

- [ ] **Step 3: Commit**

```bash
git add deploy/chart/templates/migrate-job.yaml
git commit -m "deploy: migrate Job as Helm pre-upgrade hook (alembic upgrade head)"
```

---

## Task 15: ALB Ingress

**Files:**
- Create: `deploy/chart/templates/ingress.yaml`

Routes all traffic to the frontend Service (port 80); nginx in the frontend pod handles SPA routing and proxies API/short-code traffic to its app sidecar. HTTPS when a cert ARN is provided, else HTTP.

- [ ] **Step 1: Write `deploy/chart/templates/ingress.yaml`**

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: {{ .Values.projectName }}
  namespace: {{ .Values.namespace }}
  annotations:
    kubernetes.io/ingress.class: alb
    alb.ingress.kubernetes.io/scheme: internet-facing
    alb.ingress.kubernetes.io/target-type: ip
    alb.ingress.kubernetes.io/healthcheck-path: /health
    {{- if .Values.ingress.certificateArn }}
    alb.ingress.kubernetes.io/listen-ports: '[{"HTTP":80},{"HTTPS":443}]'
    alb.ingress.kubernetes.io/ssl-redirect: "443"
    alb.ingress.kubernetes.io/certificate-arn: {{ .Values.ingress.certificateArn | quote }}
    {{- else }}
    alb.ingress.kubernetes.io/listen-ports: '[{"HTTP":80}]'
    {{- end }}
spec:
  rules:
    - {{- if .Values.ingress.host }}
      host: {{ .Values.ingress.host | quote }}
      {{- end }}
      http:
        paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: {{ .Values.projectName }}-frontend
                port:
                  number: 80
```

- [ ] **Step 2: Render-check both branches**

Run: `helm template deploy/chart --set image.appRepository=x --set image.frontendRepository=y --show-only templates/ingress.yaml`
Expected: Ingress with `listen-ports` `[{"HTTP":80}]` and no cert annotation.

Run: `helm template deploy/chart --set image.appRepository=x --set image.frontendRepository=y --set ingress.certificateArn=arn:aws:acm:x --show-only templates/ingress.yaml`
Expected: Ingress now includes `certificate-arn` and `ssl-redirect: "443"`.

- [ ] **Step 3: Commit**

```bash
git add deploy/chart/templates/ingress.yaml
git commit -m "deploy: ALB Ingress routing to frontend (HTTP/HTTPS)"
```

---

## Task 16: Rework CI/CD build job (GHCR → ECR via OIDC, two images)

**Files:**
- Modify: `.github/workflows/ci-cd.yml:125-149` (the `build` job)

Replace the GHCR push with ECR push using OIDC, building both the app and frontend images.

- [ ] **Step 1: Replace the `build` job**

Replace lines 125-149 (the entire `build:` job) with:

```yaml
  build:
    needs: [test, security, sonarqube]
    if: github.event_name == 'push' && github.ref == 'refs/heads/main'
    runs-on: ubuntu-latest
    permissions:
      contents: read
      id-token: write   # required for OIDC
    steps:
      - uses: actions/checkout@v4

      - name: Configure AWS credentials (OIDC)
        uses: aws-actions/configure-aws-credentials@v4
        with:
          role-to-assume: ${{ vars.AWS_EKS_DEPLOY_ROLE_ARN }}
          aws-region: ${{ vars.AWS_REGION }}

      - name: Log in to Amazon ECR
        id: ecr
        uses: aws-actions/amazon-ecr-login@v2

      - name: Build and push app image
        uses: docker/build-push-action@v6
        with:
          context: .
          file: Dockerfile
          push: true
          tags: |
            ${{ steps.ecr.outputs.registry }}/${{ vars.ECR_APP_REPO }}:${{ github.sha }}
            ${{ steps.ecr.outputs.registry }}/${{ vars.ECR_APP_REPO }}:latest

      - name: Build and push frontend image
        uses: docker/build-push-action@v6
        with:
          context: frontend
          file: frontend/Dockerfile
          build-args: |
            NGINX_CONF=nginx.prod.conf
          push: true
          tags: |
            ${{ steps.ecr.outputs.registry }}/${{ vars.ECR_FRONTEND_REPO }}:${{ github.sha }}
            ${{ steps.ecr.outputs.registry }}/${{ vars.ECR_FRONTEND_REPO }}:latest
```

- [ ] **Step 2: Validate workflow YAML syntax**

Run: `python -c "import yaml,sys; yaml.safe_load(open('.github/workflows/ci-cd.yml')); print('ok')"`
Expected: `ok`

- [ ] **Step 3: Commit**

```bash
git add .github/workflows/ci-cd.yml
git commit -m "ci: build app + frontend images and push to ECR via OIDC"
```

---

## Task 17: Rework CI/CD deploy job (helm upgrade to EKS) + docs

**Files:**
- Modify: `.github/workflows/ci-cd.yml:151-174` (the `deploy` job)
- Modify: `docs/DEPLOYMENT.md`

- [ ] **Step 1: Replace the `deploy` job**

Replace lines 151-174 (the entire `deploy:` job) with:

```yaml
  deploy:
    needs: build
    if: github.event_name == 'push' && github.ref == 'refs/heads/main'
    runs-on: ubuntu-latest
    environment: production
    permissions:
      contents: read
      id-token: write
    steps:
      - uses: actions/checkout@v4

      - name: Configure AWS credentials (OIDC)
        uses: aws-actions/configure-aws-credentials@v4
        with:
          role-to-assume: ${{ vars.AWS_EKS_DEPLOY_ROLE_ARN }}
          aws-region: ${{ vars.AWS_REGION }}

      - name: Set up kubectl context
        run: |
          aws eks update-kubeconfig --name "${{ vars.EKS_CLUSTER_NAME }}" --region "${{ vars.AWS_REGION }}"

      - name: Set up Helm
        uses: azure/setup-helm@v4
        with:
          version: v3.15.2

      - name: Ensure namespace exists
        run: kubectl create namespace url-shortener --dry-run=client -o yaml | kubectl apply -f -

      - name: Deploy with Helm
        run: |
          REGISTRY=$(aws ecr get-authorization-token --query 'authorizationData[0].proxyEndpoint' --output text | sed 's#https://##')
          helm upgrade --install url-shortener deploy/chart \
            --namespace url-shortener \
            --set image.appRepository="$REGISTRY/${{ vars.ECR_APP_REPO }}" \
            --set image.frontendRepository="$REGISTRY/${{ vars.ECR_FRONTEND_REPO }}" \
            --set image.tag="${{ github.sha }}" \
            --set serviceAccount.roleArn="${{ vars.APP_IRSA_ROLE_ARN }}" \
            --set externalSecrets.region="${{ vars.AWS_REGION }}" \
            --set ingress.certificateArn="${{ vars.ACM_CERTIFICATE_ARN }}" \
            --wait --timeout 10m

      - name: Show rollout status
        run: |
          kubectl -n url-shortener rollout status deployment/url-shortener-web
          kubectl -n url-shortener rollout status deployment/url-shortener-frontend
```

> **Note for executor:** the old `deploy` job injected `DATABASE_URL`/`REDIS_URL`/`BASE_URL`/`JWT_SECRET` from GitHub secrets and ran `scripts/validate-env.sh`. Both are removed — on EKS, config comes from SSM via External Secrets, not GitHub. Leave `scripts/validate-env.sh` in the repo (still used by local/dev flows) but it is no longer called from this workflow.

- [ ] **Step 2: Validate workflow YAML syntax**

Run: `python -c "import yaml,sys; yaml.safe_load(open('.github/workflows/ci-cd.yml')); print('ok')"`
Expected: `ok`

- [ ] **Step 3: Update `docs/DEPLOYMENT.md`**

Add a section documenting the EKS deployment. Append:

```markdown
## EKS Deployment

Infrastructure lives in `infra/` (Terraform) and `deploy/chart/` (Helm).

### One-time setup
1. `AWS_REGION=ap-south-1 STATE_BUCKET=<unique> ./infra/bootstrap.sh`
2. Fill `bucket`/`region` in `infra/versions.tf` backend block.
3. `cp infra/terraform.tfvars.example infra/terraform.tfvars` and fill values.
4. `cd infra && terraform init && terraform apply`
5. Note outputs: `cluster_name`, `ecr_app_url`, `ecr_frontend_url`, `app_irsa_role_arn`, `github_deploy_role_arn`.
6. Set GitHub repo **variables** (Settings → Secrets and variables → Actions → Variables):
   - `AWS_REGION`, `AWS_EKS_DEPLOY_ROLE_ARN` (= github_deploy_role_arn),
     `EKS_CLUSTER_NAME` (= cluster_name), `ECR_APP_REPO` (= `url-shortener-app`),
     `ECR_FRONTEND_REPO` (= `url-shortener-frontend`), `APP_IRSA_ROLE_ARN` (= app_irsa_role_arn),
     `ACM_CERTIFICATE_ARN` (optional).

### Per-release
Pushing to `main` runs CI → builds both images to ECR (tagged by git SHA) →
`helm upgrade --install`. The migrate Job (Helm pre-upgrade hook) runs
`alembic upgrade head` before pods roll.

### First-install secret race
If the migrate Job fails on the very first install because `url-shortener-config`
doesn't exist yet, wait for External Secrets to sync (`kubectl -n url-shortener get
secret url-shortener-config`) and re-run the deploy.
```

- [ ] **Step 4: Commit**

```bash
git add .github/workflows/ci-cd.yml docs/DEPLOYMENT.md
git commit -m "ci: deploy to EKS via helm upgrade; document EKS workflow"
```

---

## Task 18: End-to-end validation (manual, requires AWS)

**Files:** none (operational verification)

This task is gated on having AWS credentials and is the real proof the plan works. Run after all prior tasks merge.

- [ ] **Step 1: Provision infra**

Run: `cd infra && terraform init && terraform apply`
Expected: apply completes; `terraform output` shows cluster name, ECR URLs, role ARNs.

- [ ] **Step 2: Verify cluster add-ons are running**

Run: `aws eks update-kubeconfig --name url-shortener-eks --region ap-south-1 && kubectl get pods -A | grep -E 'load-balancer|external-secrets'`
Expected: `aws-load-balancer-controller` and `external-secrets` pods `Running`.

- [ ] **Step 3: Trigger a deploy**

Push to `main` (or run the workflow manually). Watch the Actions run.
Expected: `build` pushes two images to ECR; `deploy` completes `helm upgrade` with rollout success.

- [ ] **Step 4: Verify workloads and secret**

Run: `kubectl -n url-shortener get pods,svc,ingress,externalsecret`
Expected: web/flush/frontend pods `Running`, `url-shortener-config` ExternalSecret `SecretSynced`, Ingress shows an ALB address.

- [ ] **Step 5: Smoke-test the public endpoint**

Run: `curl -s http://$(kubectl -n url-shortener get ingress url-shortener -o jsonpath='{.status.loadBalancer.ingress[0].hostname}')/health`
Expected: `{"status":"ok"}`

- [ ] **Step 6: Verify migrations ran**

Run: `kubectl -n url-shortener get jobs`
Expected: `url-shortener-migrate` shows `Completions 1/1` (or was cleaned up by the hook-delete-policy after success — check `kubectl -n url-shortener logs job/...` during the run if needed).

---

## Self-Review

**Spec coverage:**
- EKS + managed node groups → Task 3 ✓
- App workloads (web/flush/frontend Deployments) → Tasks 11, 12, 13 ✓
- Migrate → Task 14 ✓
- Ingress + TLS → Task 15 ✓
- CI/CD deploy (OIDC → ECR → helm) → Tasks 16, 17 ✓
- Replace `infra/` → Tasks 1-8 recreate `infra/` for EKS ✓
- Reuse RDS/Redis (not recreate a separate data layer) → Task 4 provisions them in the same module, consistent with "replace infra/" ✓
- Helm chart deploy tool → Tasks 9-15 ✓
- Frontend in-cluster → Task 13 (nginx + app sidecar, reusing `nginx.prod.conf`) ✓

**Type/name consistency:**
- ServiceAccount name `<project>-app` is fixed in `us.serviceAccountName` (Task 9), referenced by IRSA trust (Task 6), web/flush/frontend/migrate pods, and the SecretStore auth (Task 10) — all consistent.
- Secret name `<project>-config` consistent between ExternalSecret target (Task 10) and all `secretRef`s (Tasks 11-14).
- `local.cluster_name` defined in Task 2, consumed by the EKS module (Task 3), subnet tags (Task 2), IAM (Task 8).
- GitHub variable names (`AWS_EKS_DEPLOY_ROLE_ARN`, `ECR_APP_REPO`, `ECR_FRONTEND_REPO`, `EKS_CLUSTER_NAME`, `APP_IRSA_ROLE_ARN`, `ACM_CERTIFICATE_ARN`, `AWS_REGION`) consistent between Tasks 16, 17, and DEPLOYMENT.md.

**Known risk flagged in-plan:** first-install ExternalSecret/migrate-Job race (Task 14 + Task 17 docs).
