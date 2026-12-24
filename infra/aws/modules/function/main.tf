# One Lambda function with its own role, its own log and an alias. Callers use the alias "live", never a version. So a
# release and a rollback are the same small step: the alias moves to another version.

data "aws_iam_policy_document" "assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

data "aws_iam_policy_document" "this" {
  statement {
    sid       = "Log"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.this.arn}:*"]
  }
  dynamic "statement" {
    for_each = var.permissions
    content {
      sid       = statement.key
      actions   = statement.value.actions
      resources = statement.value.resources
    }
  }
}

resource "aws_cloudwatch_log_group" "this" {
  name              = "/aws/lambda/${var.name}"
  retention_in_days = var.log_days
}

resource "aws_iam_role" "this" {
  name                 = var.name
  assume_role_policy   = data.aws_iam_policy_document.assume.json
  permissions_boundary = var.permissions_boundary
}

resource "aws_iam_role_policy" "this" {
  name   = "work"
  role   = aws_iam_role.this.id
  policy = data.aws_iam_policy_document.this.json
}

resource "aws_lambda_function" "this" {
  function_name = var.name
  description   = var.description
  role          = aws_iam_role.this.arn
  architectures = ["arm64"] # about 20 % cheaper than x86
  memory_size   = var.memory_mb
  timeout       = var.timeout_s
  publish       = true

  package_type     = var.image != null ? "Image" : "Zip"
  image_uri        = try(var.image.uri, null)
  filename         = try(var.zip.path, null)
  source_code_hash = var.zip != null ? filebase64sha256(var.zip.path) : null
  runtime          = try(var.zip.runtime, null)
  handler          = try(var.zip.handler, null)

  reserved_concurrent_executions = var.max_concurrency

  dynamic "image_config" {
    for_each = var.image != null ? [var.image.command] : []
    content {
      command = image_config.value
    }
  }

  dynamic "snap_start" {
    for_each = var.snap_start ? [1] : []
    content {
      apply_on = "PublishedVersions"
    }
  }

  environment {
    variables = var.environment
  }

  logging_config {
    log_format = "Text" # our program writes JSON itself, and CloudWatch reads metrics only from unchanged lines
    log_group  = aws_cloudwatch_log_group.this.name
  }

  lifecycle {
    precondition {
      condition     = (var.image == null) != (var.zip == null)
      error_message = "Give either an image or a zip file."
    }
  }

  depends_on = [aws_iam_role_policy.this]
}

resource "aws_lambda_alias" "live" {
  name             = "live"
  description      = "The version that visitors use"
  function_name    = aws_lambda_function.this.function_name
  function_version = aws_lambda_function.this.version
}

resource "aws_lambda_function_url" "this" {
  count              = var.url != null ? 1 : 0
  function_name      = aws_lambda_function.this.function_name
  qualifier          = aws_lambda_alias.live.name
  authorization_type = "AWS_IAM"
  invoke_mode        = var.url.stream ? "RESPONSE_STREAM" : "BUFFERED"
}
