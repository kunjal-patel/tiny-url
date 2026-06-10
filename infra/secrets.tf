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
