# A person runs this once, with their own AWS login. It creates what the release needs before it can run by itself:
#
# * a bucket for the state of OpenTofu,
# * two registries for the container images,
# * two roles for GitHub: one looks and shows a plan, the other one carries it out after a person has said yes. GitHub
#   proves who it is with a short token, so there is no AWS key that could be stolen.
#
#   cd infra/aws/bootstrap && tofu init && tofu apply

terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }
  }
}

variable "region" {
  type    = string
  default = "ap-southeast-1"
}

variable "repository" {
  description = "Repository that may deploy, as GitHub names it in its tokens: gh api repos/OWNER/NAME/actions/oidc/customization/sub"
  type        = string
  default     = "JosephkPaul@50631217/niryatpath@1505533631" # the numbers stay, even if somebody takes over an old name
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { project = "niryatpath", managed-by = "opentofu", part = "bootstrap" }
  }
}

data "aws_caller_identity" "this" {}

locals {
  account = data.aws_caller_identity.this.account_id
  ours    = "niryat-*"
  things = [
    "arn:aws:lambda:${var.region}:${local.account}:function:${local.ours}",
    "arn:aws:sqs:${var.region}:${local.account}:${local.ours}",
    "arn:aws:sns:${var.region}:${local.account}:${local.ours}",
    "arn:aws:logs:${var.region}:${local.account}:log-group:/aws/lambda/${local.ours}",
    "arn:aws:cloudwatch:${var.region}:${local.account}:alarm:${local.ours}",
    "arn:aws:scheduler:${var.region}:${local.account}:schedule/default/${local.ours}",
    "arn:aws:s3:::${local.ours}",
    "arn:aws:s3:::${local.ours}/*",
  ]
  roles  = "arn:aws:iam::${local.account}:role/${local.ours}"
  budget = "arn:aws:budgets::${local.account}:budget/${local.ours}"
}

# --- state ----------------------------------------------------------------------------------------------------------------

resource "aws_s3_bucket" "state" {
  bucket = "niryatpath-state-${local.account}"
  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_versioning" "state" {
  bucket = aws_s3_bucket.state.id
  versioning_configuration {
    status = "Enabled"
  }
}

# Old plans are of no use, and old versions of the state only for a while.
resource "aws_s3_bucket_lifecycle_configuration" "state" {
  bucket = aws_s3_bucket.state.id
  rule {
    id     = "plans"
    status = "Enabled"
    filter {
      prefix = "plans/"
    }
    expiration {
      days = 14
    }
  }
  rule {
    id     = "old-versions"
    status = "Enabled"
    filter {}
    noncurrent_version_expiration {
      noncurrent_days = 90
    }
  }
}

resource "aws_s3_bucket_public_access_block" "state" {
  bucket                  = aws_s3_bucket.state.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# --- images ---------------------------------------------------------------------------------------------------------------

resource "aws_ecr_repository" "this" {
  for_each             = toset(["api", "tasks"])
  name                 = "niryat/${each.key}"
  image_tag_mutability = "IMMUTABLE"
  image_scanning_configuration {
    scan_on_push = true
  }
}

# A function stops when its image disappears. So a release marks its images, and images for a plan never push them out: AWS
# leaves an image to the first rule that fits its tag.
resource "aws_ecr_lifecycle_policy" "this" {
  for_each   = aws_ecr_repository.this
  repository = each.value.name
  policy = jsonencode({
    rules = [
      {
        rulePriority = 1
        description  = "Five releases are enough to go back"
        selection    = { tagStatus = "tagged", tagPrefixList = ["live-"], countType = "imageCountMoreThan", countNumber = 5 }
        action       = { type = "expire" }
      },
      {
        rulePriority = 2
        description  = "The others were only built for a plan"
        selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 3 }
        action       = { type = "expire" }
      },
    ]
  })
}

# Lambda reads the image when it creates a function.
data "aws_iam_policy_document" "registry" {
  statement {
    actions = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
    condition {
      test     = "StringLike"
      variable = "aws:sourceArn"
      values   = ["arn:aws:lambda:${var.region}:${local.account}:function:${local.ours}"]
    }
  }
}

resource "aws_ecr_repository_policy" "this" {
  for_each   = aws_ecr_repository.this
  repository = each.value.name
  policy     = data.aws_iam_policy_document.registry.json
}

# --- the most that a role of the app may ever do --------------------------------------------------------------------------

data "aws_iam_policy_document" "boundary" {
  statement {
    sid = "WhatTheAppNeeds"
    actions = [
      "logs:CreateLogStream", "logs:PutLogEvents", "ssm:GetParametersByPath", "lambda:InvokeFunction",
      "lambda:InvokeFunctionUrl", "sqs:SendMessage", "sqs:ReceiveMessage", "sqs:DeleteMessage",
      "sqs:GetQueueAttributes", "bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream",
    ]
    resources = ["*"]
  }
  statement {
    sid       = "SecretsOnlyThroughTheParameterStore"
    actions   = ["kms:Decrypt"]
    resources = ["*"]
    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["ssm.${var.region}.amazonaws.com"]
    }
  }
}

resource "aws_iam_policy" "boundary" {
  name        = "niryat-boundary"
  description = "Limits every role that the release creates, whatever its own policy says"
  policy      = data.aws_iam_policy_document.boundary.json
}

# --- GitHub ---------------------------------------------------------------------------------------------------------------

resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

locals {
  # Role -> environment in GitHub. Allow both environments only for main and for tags, and give "production" a reviewer.
  environments = { plan = "plan", release = "production" }
}

data "aws_iam_policy_document" "github" {
  for_each = local.environments
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github.arn]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }
    # Only a job that uses this environment, not every workflow of the repository.
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = ["repo:${var.repository}:environment:${each.value}"]
    }
  }
}

resource "aws_iam_role" "github" {
  for_each           = local.environments
  name               = "niryatpath-${each.key}" # not niryat-*, so the release cannot change its own role
  assume_role_policy = data.aws_iam_policy_document.github[each.key].json
}

data "aws_iam_policy_document" "images" {
  statement {
    sid       = "SignInToTheRegistry"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }
  statement {
    sid = "Images"
    actions = [
      "ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:CompleteLayerUpload", "ecr:DescribeImages",
      "ecr:DescribeRepositories", "ecr:GetDownloadUrlForLayer", "ecr:GetRepositoryPolicy", "ecr:InitiateLayerUpload",
      "ecr:PutImage", "ecr:UploadLayerPart",
    ]
    resources = [for repository in aws_ecr_repository.this : repository.arn]
  }
}

resource "aws_iam_role_policy" "images" {
  for_each = aws_iam_role.github
  name     = "images"
  role     = each.value.id
  policy   = data.aws_iam_policy_document.images.json
}

data "aws_iam_policy_document" "work" {
  for_each = {
    # Reads how things are set up, but no secret, no log and no message.
    plan = {
      state = ["s3:GetObject"]
      things = [
        "cloudwatch:Describe*", "cloudwatch:List*", "lambda:Get*", "lambda:List*", "logs:List*", "s3:Get*", "s3:List*",
        "scheduler:Get*", "scheduler:List*", "sns:Get*", "sns:List*", "sqs:Get*", "sqs:List*",
      ]
      without_names = [
        "cloudfront:Describe*", "cloudfront:Get*", "cloudfront:List*", "lambda:GetEventSourceMapping",
        "lambda:ListTags", "logs:DescribeLogGroups", "sns:GetSubscriptionAttributes",
      ]
      budget = ["budgets:ViewBudget", "budgets:ListTagsForResource"]
      roles  = []
    }
    release = {
      state  = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
      things = ["cloudwatch:*", "lambda:*", "logs:*", "s3:*", "scheduler:*", "sns:*", "sqs:*"]
      without_names = [
        "cloudfront:*", "lambda:CreateEventSourceMapping", "lambda:DeleteEventSourceMapping",
        "lambda:GetEventSourceMapping", "lambda:ListTags", "lambda:TagResource", "lambda:UpdateEventSourceMapping",
        "logs:DescribeLogGroups", "sns:GetSubscriptionAttributes", "sns:Unsubscribe",
      ]
      budget = ["budgets:ViewBudget", "budgets:ModifyBudget", "budgets:ListTagsForResource", "budgets:TagResource"]
      roles  = ["iam:DeleteRole", "iam:DeleteRolePolicy", "iam:TagRole", "iam:UpdateAssumeRolePolicy"]
    }
  }

  statement {
    sid       = "FindTheState"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.state.arn]
  }
  statement {
    sid       = "State"
    actions   = each.value.state
    resources = ["${aws_s3_bucket.state.arn}/*"]
  }
  statement {
    sid       = "OurOwnThings"
    actions   = each.value.things
    resources = local.things
  }
  # AWS does not support names for these actions, or it gives their resources random names.
  statement {
    sid       = "WithoutNames"
    actions   = each.value.without_names
    resources = ["*"]
  }
  statement {
    sid       = "Budget"
    actions   = each.value.budget
    resources = [local.budget]
  }
  statement {
    sid = "Roles"
    actions = concat(each.value.roles, [
      "iam:GetRole", "iam:GetRolePolicy", "iam:ListAttachedRolePolicies", "iam:ListInstanceProfilesForRole",
      "iam:ListRolePolicies",
    ])
    resources = [local.roles]
  }
}

resource "aws_iam_role_policy" "work" {
  for_each = aws_iam_role.github
  name     = "work"
  role     = each.value.id
  policy   = data.aws_iam_policy_document.work[each.key].json
}

# The plan names accounts and addresses. So it goes into the private bucket, and not to GitHub.
data "aws_iam_policy_document" "plan" {
  statement {
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.state.arn}/plans/*"]
  }
}

resource "aws_iam_role_policy" "plan" {
  name   = "store-the-plan"
  role   = aws_iam_role.github["plan"].id
  policy = data.aws_iam_policy_document.plan.json
}

data "aws_iam_policy_document" "release" {
  # Without this condition, the release could create a role that may do everything, and then use it.
  statement {
    sid       = "CreateRolesOnlyInsideTheBoundary"
    actions   = ["iam:CreateRole", "iam:PutRolePolicy", "iam:PutRolePermissionsBoundary"]
    resources = [local.roles]
    condition {
      test     = "StringEquals"
      variable = "iam:PermissionsBoundary"
      values   = [aws_iam_policy.boundary.arn]
    }
  }
  statement {
    sid       = "GiveRolesToServices"
    actions   = ["iam:PassRole"]
    resources = [local.roles]
    condition {
      test     = "StringEquals"
      variable = "iam:PassedToService"
      values   = ["lambda.amazonaws.com", "scheduler.amazonaws.com"]
    }
  }
  # The release changes the structure of the database before it switches to the new version.
  statement {
    sid       = "AddressOfTheDatabase"
    actions   = ["ssm:GetParametersByPath"]
    resources = ["arn:aws:ssm:${var.region}:${local.account}:parameter/niryat/*"]
  }
}

resource "aws_iam_role_policy" "release" {
  name   = "release"
  role   = aws_iam_role.github["release"].id
  policy = data.aws_iam_policy_document.release.json
}

# --- what to write into GitHub: Settings, Secrets and variables, Actions, Variables ---------------------------------------

output "github_variables" {
  value = {
    AWS_REGION               = var.region
    AWS_PLAN_ROLE            = aws_iam_role.github["plan"].arn
    AWS_RELEASE_ROLE         = aws_iam_role.github["release"].arn
    AWS_STATE_BUCKET         = aws_s3_bucket.state.id
    AWS_REGISTRY             = split("/", aws_ecr_repository.this["api"].repository_url)[0]
    AWS_PERMISSIONS_BOUNDARY = aws_iam_policy.boundary.arn
  }
}
