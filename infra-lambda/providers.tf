provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project   = var.project_name
      ManagedBy = "terraform"
      Variant   = "lambda"
    }
  }
}

# CloudFront ACM certs must be in us-east-1. Declared for future custom-domain TLS.
provider "aws" {
  alias  = "us_east_1"
  region = "us-east-1"

  default_tags {
    tags = {
      Project   = var.project_name
      ManagedBy = "terraform"
      Variant   = "lambda"
    }
  }
}

data "aws_availability_zones" "available" {
  state = "available"
}
