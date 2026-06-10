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
