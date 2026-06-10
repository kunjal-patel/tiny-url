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
