locals {
  app_namespace       = var.project_name
  app_service_account = "${var.project_name}-app"
  ssm_param_arn_glob  = "arn:aws:ssm:${var.aws_region}:${data.aws_caller_identity.current.account_id}:parameter/${var.project_name}/*"
}

# Policy: read this project's SSM parameters (and decrypt SecureStrings).
data "aws_iam_policy_document" "app_ssm_read" {
  statement {
    actions   = ["ssm:GetParameter", "ssm:GetParameters", "ssm:GetParametersByPath"]
    resources = [local.ssm_param_arn_glob]
  }
  statement {
    actions   = ["kms:Decrypt"]
    resources = ["*"]
  }
}

resource "aws_iam_policy" "ssm_read" {
  name   = "${var.project_name}-ssm-read"
  policy = data.aws_iam_policy_document.app_ssm_read.json
}

# IRSA role assumable by the app ServiceAccount via the cluster OIDC provider.
module "app_irsa" {
  source  = "terraform-aws-modules/iam/aws//modules/iam-role-for-service-accounts-eks"
  version = "~> 5.0"

  role_name = "${var.project_name}-app-irsa"

  oidc_providers = {
    main = {
      provider_arn               = module.eks.oidc_provider_arn
      namespace_service_accounts = ["${local.app_namespace}:${local.app_service_account}"]
    }
  }
}

resource "aws_iam_role_policy_attachment" "app_ssm" {
  role       = module.app_irsa.iam_role_name
  policy_arn = aws_iam_policy.ssm_read.arn
}
