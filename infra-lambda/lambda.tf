locals {
  image_uri = "${aws_ecr_repository.app.repository_url}:${var.image_tag}"

  # Env vars injected into every function. SSM holds the source of truth; we read
  # the resolved values here so the app gets plain env vars (config.py reads these).
  common_env = {
    ENVIRONMENT          = "production"
    RUN_BACKGROUND_FLUSH = "0"     # never run the in-process loop under Lambda
    SCREENING_FAIL_OPEN  = "false" # validate_security_config rejects fail-open outside dev
    DATABASE_URL         = aws_ssm_parameter.database_url.value
    ALEMBIC_DATABASE_URL = aws_ssm_parameter.alembic_database_url.value
    REDIS_URL            = aws_ssm_parameter.redis_url.value
    BASE_URL             = aws_ssm_parameter.base_url.value
    JWT_SECRET           = aws_ssm_parameter.jwt_secret.value
  }
}

resource "aws_cloudwatch_log_group" "web" {
  name              = "/aws/lambda/${var.project_name}-web"
  retention_in_days = 14
}

resource "aws_cloudwatch_log_group" "flush" {
  name              = "/aws/lambda/${var.project_name}-flush"
  retention_in_days = 14
}

resource "aws_lambda_function" "web" {
  function_name = "${var.project_name}-web"
  role          = aws_iam_role.lambda_exec.arn
  package_type  = "Image"
  image_uri     = local.image_uri
  memory_size   = var.lambda_memory
  timeout       = var.lambda_timeout

  image_config {
    command = ["app.lambda_web.handler"]
  }

  vpc_config {
    subnet_ids         = aws_subnet.private[*].id
    security_group_ids = [aws_security_group.lambda.id]
  }

  environment {
    variables = local.common_env
  }

  depends_on = [aws_cloudwatch_log_group.web]

  # CI updates the image via update-function-code; ignore tag drift so TF doesn't fight CI.
  lifecycle {
    ignore_changes = [image_uri]
  }
}

resource "aws_lambda_function" "flush" {
  function_name = "${var.project_name}-flush"
  role          = aws_iam_role.lambda_exec.arn
  package_type  = "Image"
  image_uri     = local.image_uri
  memory_size   = 512
  timeout       = var.flush_timeout

  image_config {
    command = ["app.lambda_flush.handler"]
  }

  vpc_config {
    subnet_ids         = aws_subnet.private[*].id
    security_group_ids = [aws_security_group.lambda.id]
  }

  environment {
    variables = local.common_env
  }

  depends_on = [aws_cloudwatch_log_group.flush]

  lifecycle {
    ignore_changes = [image_uri]
  }
}

# Public Function URL for the web Lambda; CloudFront uses this as a custom origin.
# AuthType NONE because CloudFront is the gate (no IAM signing from the CDN edge).
resource "aws_lambda_function_url" "web" {
  function_name      = aws_lambda_function.web.function_name
  authorization_type = "NONE"
}
