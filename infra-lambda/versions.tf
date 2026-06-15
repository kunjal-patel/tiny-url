terraform {
  required_version = ">= 1.7.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }

  # Backend values are intentionally hardcoded (Terraform forbids variables here).
  # Replace bucket/region with what infra-lambda/bootstrap.sh created, then:
  #   terraform init
  # NOTE the key differs from the ECS module so the two states never collide.
  backend "s3" {
    bucket         = "REPLACE_WITH_STATE_BUCKET"
    key            = "url-shortener/lambda.tfstate"
    region         = "REPLACE_WITH_AWS_REGION"
    dynamodb_table = "url-shortener-tf-locks"
    encrypt        = true
  }
}
