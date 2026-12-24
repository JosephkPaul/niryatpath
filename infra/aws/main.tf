data "aws_caller_identity" "this" {}

locals {
  name       = "niryat-${var.environment}"
  account    = data.aws_caller_identity.this.account_id
  parameters = "/niryat/${var.environment}"

  # Both Python functions run the same program with the same settings. There is no secret here: the program reads the
  # address of the database and the signing key from the Parameter Store.
  settings = {
    NIRYAT_PARAMETERS              = local.parameters
    NIRYAT_RELEASE                 = var.release
    NIRYAT_RULES_ENGINE_URL        = trimsuffix(module.engine.url, "/")
    NIRYAT_RULES_ENGINE_AWS_REGION = var.region
    NIRYAT_JOB_QUEUE_URL           = aws_sqs_queue.jobs.url
    NIRYAT_CLIENT_IP_HEADER        = "x-viewer-ip"
    NIRYAT_DATABASE_POOL_SIZE      = "2" # an instance works on one request at a time
    NIRYAT_LLM_PROVIDER            = var.llm_provider
    NIRYAT_LLM_MODEL               = var.llm_model
    NIRYAT_AWS_REGION              = var.region
    NIRYAT_DAILY_BUDGET_USD        = tostring(var.daily_budget_usd)
    NIRYAT_DAILY_QUESTION_LIMIT    = tostring(var.daily_question_limit)
    NIRYAT_ALLOW_SIGNUP            = tostring(var.allow_signup)
    NIRYAT_RULES_ENGINE_TIMEOUT_S  = "15"
    AWS_LWA_ASYNC_INIT             = "true" # a slow first start may take longer than the ten seconds that Lambda allows
  }

  # A profile such as global.anthropic.claude-haiku-5-5 decides where the model behind it may calculate.
  claude = regex("anthropic\\..+", var.llm_model)

  permissions = merge({
    Settings = {
      actions   = ["ssm:GetParametersByPath"]
      resources = [for end in ["", "/*"] : "arn:aws:ssm:${var.region}:${local.account}:parameter${local.parameters}${end}"]
    }
    AskTheRulesEngine = {
      actions   = ["lambda:InvokeFunctionUrl", "lambda:InvokeFunction"]
      resources = [module.engine.alias_arn]
    }
    AnnounceJobs = {
      actions   = ["sqs:SendMessage"]
      resources = [aws_sqs_queue.jobs.arn]
    }
    }, var.llm_provider != "bedrock" ? {} : {
    AskClaude = {
      actions = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
      resources = [
        "arn:aws:bedrock:${var.region}:${local.account}:inference-profile/${var.llm_model}",
        "arn:aws:bedrock:*::foundation-model/${local.claude}",
        "arn:aws:bedrock:::foundation-model/${local.claude}", # AWS leaves the region empty for "global"
      ]
    }
  })
}

module "engine" {
  source               = "./modules/function"
  name                 = "${local.name}-engine"
  description          = "Rules of origin and landed cost (Java)"
  memory_mb            = 1024
  timeout_s            = 20
  snap_start           = true # free for Java
  max_concurrency      = var.max_concurrency.engine
  permissions_boundary = var.permissions_boundary
  zip = {
    path    = var.engine_zip
    runtime = "java21"
    handler = "dev.niryatpath.rules.lambda.LambdaHandler::handleRequest"
  }
  url = { stream = false }
}

module "api" {
  source               = "./modules/function"
  name                 = "${local.name}-api"
  description          = "API and assistant (Python)"
  memory_mb            = 1769 # one full processor, because the search models calculate
  timeout_s            = 120
  snap_start           = var.snap_start
  max_concurrency      = var.max_concurrency.api
  permissions          = local.permissions
  permissions_boundary = var.permissions_boundary
  image                = { uri = var.images.api, command = ["niryat", "serve"] }
  url                  = { stream = true }
  environment = merge(local.settings, {
    AWS_LWA_INVOKE_MODE = "response_stream"
    # Programs send their token in this header, because CloudFront uses "Authorization" for its own signature.
    AWS_LWA_AUTHORIZATION_SOURCE = "X-Niryat-Token"
    }, var.snap_start ? {
    AWS_LWA_SNAPSTART_BEFORE_CHECKPOINT_PATH = "/snapstart/before"
    AWS_LWA_SNAPSTART_AFTER_RESTORE_PATH     = "/snapstart/after"
  } : {})
}

module "tasks" {
  source               = "./modules/function"
  name                 = "${local.name}-tasks"
  description          = "Export plans and the daily run (Python)"
  memory_mb            = 1769
  timeout_s            = 600
  max_concurrency      = -1 # the queue limits it, see below
  permissions_boundary = var.permissions_boundary
  image                = { uri = var.images.tasks, command = ["niryat", "tasks"] }
  permissions = merge(local.permissions, {
    ReadTheQueue = {
      actions   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"]
      resources = [aws_sqs_queue.jobs.arn]
    }
    ReportLostEvents = {
      actions   = ["sqs:SendMessage"]
      resources = [aws_sqs_queue.dead.arn]
    }
  })
  environment = merge(local.settings, {
    NIRYAT_WATCH_DAILY         = "true"
    AWS_LWA_PASS_THROUGH_PATH  = "/events"
    AWS_LWA_ERROR_STATUS_CODES = "400-599" # otherwise Lambda would call a failed run a success
  })
}

module "site" {
  source          = "./modules/site"
  name            = local.name
  api_url         = module.api.url
  domain_names    = var.domain_names
  certificate_arn = var.certificate_arn
}

# CloudFront is the only visitor that may call the API, and only our own distribution. AWS wants both permissions.
resource "aws_lambda_permission" "cloudfront" {
  for_each      = { url = "lambda:InvokeFunctionUrl", invoke = "lambda:InvokeFunction" }
  statement_id  = "cloudfront-${each.key}"
  action        = each.value
  function_name = module.api.name
  qualifier     = module.api.alias
  principal     = "cloudfront.amazonaws.com"
  source_arn    = module.site.distribution_arn

  function_url_auth_type   = each.key == "url" ? "AWS_IAM" : null
  invoked_via_function_url = each.key == "invoke" ? true : null
}
