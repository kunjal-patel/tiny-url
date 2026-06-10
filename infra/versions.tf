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
  # Locking uses S3-native lockfiles (use_lockfile), so no DynamoDB table is needed.
  backend "s3" {
    bucket       = "REPLACE_WITH_STATE_BUCKET"
    key          = "url-shortener/terraform.tfstate"
    region       = "REPLACE_WITH_AWS_REGION"
    use_lockfile = true
    encrypt      = true
  }
}
