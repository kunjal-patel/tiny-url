terraform {
  required_version = ">= 1.10.0"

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
