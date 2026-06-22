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
