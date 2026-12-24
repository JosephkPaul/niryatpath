# Checks the plan without an AWS account: every answer of AWS is invented. Run it with: tofu test

mock_provider "aws" {
  mock_data "aws_iam_policy_document" {
    defaults = { json = "{}" }
  }
  mock_data "aws_caller_identity" {
    defaults = { account_id = "111122223333" }
  }
  mock_resource "aws_lambda_function_url" {
    defaults = { function_url = "https://abc123.lambda-url.ap-southeast-1.on.aws/" }
  }
  mock_resource "aws_lambda_alias" {
    defaults = { arn = "arn:aws:lambda:ap-southeast-1:111122223333:function:niryat-prod:live" }
  }
  mock_resource "aws_sqs_queue" {
    defaults = { arn = "arn:aws:sqs:ap-southeast-1:111122223333:niryat-prod-jobs" }
  }
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::111122223333:role/niryat-prod" }
  }
  mock_resource "aws_cloudfront_distribution" {
    defaults = {
      arn         = "arn:aws:cloudfront::111122223333:distribution/E1"
      domain_name = "d111111abcdef8.cloudfront.net"
    }
  }
  mock_resource "aws_cloudfront_function" {
    defaults = { arn = "arn:aws:cloudfront::111122223333:function/pages" }
  }
  mock_resource "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:ap-southeast-1:111122223333:niryat-prod-alarms" }
  }
}

variables {
  alarm_email = "alarms@example.com"
  release     = "abc1234"
  engine_zip  = "tests/empty.zip"
  images = {
    api   = "111122223333.dkr.ecr.ap-southeast-1.amazonaws.com/niryat/api@sha256:0000000000000000000000000000000000000000000000000000000000000000"
    tasks = "111122223333.dkr.ecr.ap-southeast-1.amazonaws.com/niryat/tasks@sha256:0000000000000000000000000000000000000000000000000000000000000000"
  }
}

run "nobody_reaches_a_function_without_a_signature" {
  assert {
    condition     = module.api.authorization == "AWS_IAM" && module.engine.authorization == "AWS_IAM"
    error_message = "A function URL without a signature is open to everybody."
  }
  assert {
    condition     = module.tasks.url == null
    error_message = "The tasks need no address. Only events may reach them."
  }
  assert {
    condition     = alltrue([for p in aws_lambda_permission.cloudfront : p.source_arn == module.site.distribution_arn])
    error_message = "Only our own distribution may call the API, not the one of a stranger."
  }
}

run "no_secret_is_part_of_the_configuration" {
  assert {
    condition = length(setintersection(
      keys(merge(module.api.environment, module.tasks.environment)),
      ["NIRYAT_DATABASE_URL", "NIRYAT_JWT_SECRET"],
    )) == 0
    error_message = "Secrets belong into the Parameter Store."
  }
  assert {
    condition     = module.api.environment["NIRYAT_PARAMETERS"] == "/niryat/prod"
    error_message = "The program has to know where its secrets are."
  }
}

run "answers_arrive_word_by_word" {
  assert {
    condition     = module.api.invoke_mode == "RESPONSE_STREAM" && module.api.environment["AWS_LWA_INVOKE_MODE"] == "response_stream"
    error_message = "The adapter and the function URL must both stream."
  }
}

run "a_crashed_plan_comes_back_after_its_lease" {
  assert {
    condition     = aws_sqs_queue.jobs.visibility_timeout_seconds > 900
    error_message = "The message must stay hidden longer than LEASE in jobs.py (15 minutes), or the retry finds a locked job."
  }
  assert {
    condition     = jsondecode(aws_sqs_queue.jobs.redrive_policy).maxReceiveCount > 3
    error_message = "After MAX_ATTEMPTS in jobs.py (3), one more message has to come. It closes the plan."
  }
}

run "the_cheap_start_is_the_default_and_the_fast_one_is_complete" {
  variables {
    snap_start = true
  }
  assert {
    condition     = module.api.environment["AWS_LWA_SNAPSTART_BEFORE_CHECKPOINT_PATH"] == "/snapstart/before"
    error_message = "SnapStart needs the hooks of the program."
  }
}

run "offline_mode_cannot_call_a_model" {
  variables {
    llm_provider = "offline"
  }
  assert {
    condition     = !contains(keys(local.permissions), "AskClaude")
    error_message = "Without a model there must be no permission for one."
  }
}

run "the_app_may_ask_its_own_model_and_no_other" {
  assert {
    condition = toset(local.permissions.AskClaude.resources) == toset([
      "arn:aws:bedrock:ap-southeast-1:111122223333:inference-profile/global.anthropic.claude-haiku-5-5",
      "arn:aws:bedrock:*::foundation-model/anthropic.claude-haiku-5-5",
      "arn:aws:bedrock:::foundation-model/anthropic.claude-haiku-5-5",
    ])
    error_message = "AWS asks for the profile, for the model in our region, and for the model anywhere."
  }
}

run "a_model_without_a_profile_is_refused" {
  command = plan
  variables {
    llm_model = "anthropic.claude-haiku-5-5"
  }
  expect_failures = [var.llm_model]
}

run "a_model_that_is_too_old_is_refused" {
  command = plan
  variables {
    llm_model = "global.anthropic.claude-haiku-4-5-20251001-v1:0"
  }
  expect_failures = [var.llm_model]
}

run "alarms_count_answers_with_errors" {
  assert {
    condition     = alltrue([for name in ["api-errors", "engine-errors"] : aws_cloudwatch_metric_alarm.this[name].metric_name == "Url5xxCount"])
    error_message = "Both programs give an answer after an error too. Lambda counts it as Url5xxCount, and not as Errors."
  }
}

run "alarms_stay_free" {
  assert {
    condition     = length(aws_cloudwatch_metric_alarm.this) <= 10
    error_message = "Only the first ten alarms are free."
  }
}

run "images_need_a_digest" {
  command = plan
  variables {
    images = { api = "repo/api:latest", tasks = "repo/tasks:latest" }
  }
  expect_failures = [var.images]
}

run "own_names_need_a_certificate" {
  command = plan
  variables {
    domain_names = ["app.example.com"]
  }
  expect_failures = [var.certificate_arn]
}
