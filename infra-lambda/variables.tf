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
