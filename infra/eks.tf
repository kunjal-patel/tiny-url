module "eks" {
  source  = "terraform-aws-modules/eks/aws"
  version = "~> 20.0"

  cluster_name    = local.cluster_name
  cluster_version = var.cluster_version

  cluster_endpoint_public_access = true

  vpc_id     = aws_vpc.main.id
  subnet_ids = aws_subnet.private[*].id

  # IRSA (OIDC provider) is required for External Secrets + LB Controller.
  enable_irsa = true

  eks_managed_node_groups = {
    default = {
      instance_types = [var.node_instance_type]
      desired_size   = var.node_desired_size
      min_size       = var.node_min_size
      max_size       = var.node_max_size
      subnet_ids     = aws_subnet.private[*].id
    }
  }

  # Let the Terraform identity administer the cluster after creation.
  enable_cluster_creator_admin_permissions = true

  tags = { Project = var.project_name }
}
