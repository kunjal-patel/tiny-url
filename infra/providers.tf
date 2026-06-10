provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project   = var.project_name
      ManagedBy = "terraform"
    }
  }
}

# AZs available in the chosen region; sliced to var.az_count where needed.
data "aws_availability_zones" "available" {
  state = "available"
}
