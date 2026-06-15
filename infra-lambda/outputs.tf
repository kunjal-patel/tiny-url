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
