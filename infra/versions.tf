terraform {
  required_version = ">= 1.7.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }

  # Local state: terraform.tfstate lives on disk under infra/ (gitignored).
  # No S3 bucket or AWS creds needed to `terraform init`. Fine for a solo POC.
  # To move to shared/remote state later, swap this for a `backend "s3"` block
  # (see infra/bootstrap.sh) and run `terraform init -migrate-state`.
  backend "local" {}
}
