# One-time setup, run once from CloudShell (local state is fine here):
#   - S3 bucket for the main stack's Terraform state
#   - GitHub OIDC trust so GitHub Actions deploys without long-lived AWS keys
#   - A deploy role limited to this project's resources

terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

variable "region" {
  type    = string
  default = "eu-north-1"
}

variable "github_repo" {
  description = "owner/repo allowed to deploy"
  type        = string
  default     = "khaled-khames/zk-attendance-aws"
}

variable "github_oidc_subject" {
  description = "Exact OIDC sub claim. Newer GitHub tokens embed owner/repo IDs (owner@ID/repo@ID); copy it from the CloudTrail AssumeRoleWithWebIdentity event if needed."
  type        = string
  default     = "repo:khaled-khames@349212737/zk-attendance-aws@1504140867:ref:refs/heads/main"
}

variable "create_oidc_provider" {
  description = "false if the account already has token.actions.githubusercontent.com"
  type        = bool
  default     = true
}

provider "aws" {
  region = var.region
}

data "aws_caller_identity" "me" {}

locals {
  account = data.aws_caller_identity.me.account_id
  prefix  = "zk-attendance"
}

resource "aws_s3_bucket" "state" {
  bucket = "${local.prefix}-tfstate-${local.account}"
}

resource "aws_s3_bucket_versioning" "state" {
  bucket = aws_s3_bucket.state.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_public_access_block" "state" {
  bucket                  = aws_s3_bucket.state.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "state" {
  bucket = aws_s3_bucket.state.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_iam_openid_connect_provider" "github" {
  count          = var.create_oidc_provider ? 1 : 0
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

data "aws_iam_openid_connect_provider" "github" {
  count = var.create_oidc_provider ? 0 : 1
  url   = "https://token.actions.githubusercontent.com"
}

locals {
  oidc_arn = var.create_oidc_provider ? aws_iam_openid_connect_provider.github[0].arn : data.aws_iam_openid_connect_provider.github[0].arn
}

resource "aws_iam_role" "deploy" {
  name = "${local.prefix}-github-deploy"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Federated = local.oidc_arn }
      Action    = "sts:AssumeRoleWithWebIdentity"
      Condition = {
        # Only the main branch of this repo may deploy (not forks, not PRs).
        StringEquals = {
          "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
          "token.actions.githubusercontent.com:sub" = var.github_oidc_subject
        }
      }
    }]
  })
}

resource "aws_iam_role_policy" "deploy" {
  role = aws_iam_role.deploy.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "State"
        Effect   = "Allow"
        Action   = ["s3:ListBucket", "s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
        Resource = [aws_s3_bucket.state.arn, "${aws_s3_bucket.state.arn}/*"]
      },
      {
        Sid    = "ProjectResources"
        Effect = "Allow"
        Action = ["dynamodb:*", "lambda:*", "logs:*", "events:*"]
        Resource = [
          "arn:aws:dynamodb:${var.region}:${local.account}:table/${local.prefix}*",
          "arn:aws:lambda:${var.region}:${local.account}:function:${local.prefix}-*",
          "arn:aws:logs:${var.region}:${local.account}:log-group:/aws/lambda/${local.prefix}-*",
          "arn:aws:events:${var.region}:${local.account}:rule/${local.prefix}-*",
        ]
      },
      {
        Sid      = "Describe"
        Effect   = "Allow"
        Action   = ["logs:DescribeLogGroups", "lambda:GetAccountSettings", "acm:DescribeCertificate", "acm:ListCertificates"]
        Resource = "*"
      },
      {
        Sid    = "Roles"
        Effect = "Allow"
        Action = [
          "iam:GetRole", "iam:CreateRole", "iam:DeleteRole", "iam:UpdateAssumeRolePolicy", "iam:TagRole",
          "iam:UntagRole", "iam:PutRolePolicy", "iam:GetRolePolicy", "iam:DeleteRolePolicy",
          "iam:ListRolePolicies", "iam:ListAttachedRolePolicies", "iam:ListInstanceProfilesForRole", "iam:PassRole",
        ]
        Resource = "arn:aws:iam::${local.account}:role/${local.prefix}-*"
      },
      {
        # CloudFront has weak resource-level support for create calls.
        Sid      = "CloudFront"
        Effect   = "Allow"
        Action   = ["cloudfront:*"]
        Resource = "*"
      },
    ]
  })
}

output "state_bucket" {
  value = aws_s3_bucket.state.bucket
}

output "deploy_role_arn" {
  description = "Put this in the GitHub repo variable AWS_DEPLOY_ROLE_ARN"
  value       = aws_iam_role.deploy.arn
}

# Added for the dashboard (step 3): Cognito, API Gateway and the site bucket.
resource "aws_iam_role_policy" "dashboard" {
  name = "dashboard"
  role = aws_iam_role.deploy.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "CognitoCreate"
        Effect   = "Allow"
        Action   = ["cognito-idp:CreateUserPool", "cognito-idp:ListUserPools", "cognito-idp:ListTagsForResource"]
        Resource = "*"
      },
      {
        Sid      = "CognitoPool"
        Effect   = "Allow"
        Action   = ["cognito-idp:*"]
        Resource = "arn:aws:cognito-idp:${var.region}:${local.account}:userpool/*"
      },
      {
        Sid      = "HttpApi"
        Effect   = "Allow"
        Action   = ["apigateway:*"]
        Resource = "arn:aws:apigateway:${var.region}::/*"
      },
      {
        Sid      = "SiteBucket"
        Effect   = "Allow"
        Action   = ["s3:*"]
        Resource = ["arn:aws:s3:::${local.prefix}-site-*", "arn:aws:s3:::${local.prefix}-site-*/*"]
      },
    ]
  })
}
