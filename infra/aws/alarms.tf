# Few alarms, and each one needs a person. The first ten are free.

resource "aws_sns_topic" "alarms" {
  name = "${local.name}-alarms"
}

resource "aws_sns_topic_subscription" "mail" {
  topic_arn = aws_sns_topic.alarms.arn
  protocol  = "email"
  endpoint  = var.alarm_email
}

locals {
  alarms = {
    api-errors = {
      text       = "The API answers with errors.", namespace = "AWS/Lambda", metric = "Url5xxCount", above = 5, minutes = 5
      dimensions = { FunctionName = module.api.name, Resource = "${module.api.name}:${module.api.alias}" }
    }
    api-throttled = {
      text       = "More visitors than allowed instances.", namespace = "AWS/Lambda", metric = "Throttles", above = 0, minutes = 5
      dimensions = { FunctionName = module.api.name }
    }
    engine-errors = {
      # Not "Errors": the Java program answers with 500 after an error, so for Lambda every call was a success.
      text       = "The rules engine fails.", namespace = "AWS/Lambda", metric = "Url5xxCount", above = 2, minutes = 5
      dimensions = { FunctionName = module.engine.name, Resource = "${module.engine.name}:${module.engine.alias}" }
    }
    lost-work = {
      text       = "A message could not be handled, or the daily run failed. Look into the queue ${aws_sqs_queue.dead.name}."
      namespace  = "AWS/SQS", metric = "ApproximateNumberOfMessagesVisible", above = 0, minutes = 15
      dimensions = { QueueName = aws_sqs_queue.dead.name }
    }
    failed-plans = {
      text       = "A plan failed in all of its attempts.", namespace = "NiryatPath", metric = "FailedPlans", above = 0, minutes = 5
      dimensions = { Environment = "cloud" }
    }
    failed-answers = {
      text       = "The assistant breaks off, or templates answer because the model fails.", namespace = "NiryatPath", metric = "FailedAnswers", above = 3, minutes = 15
      dimensions = { Environment = "cloud" }
    }
    model-cost = {
      text       = "Today's budget for models is almost spent. After that, templates answer until midnight UTC."
      namespace  = "NiryatPath", metric = "ModelCostUsd", above = var.daily_budget_usd * 0.8, minutes = 1440
      dimensions = { Environment = "cloud" }
    }
  }
}

resource "aws_cloudwatch_metric_alarm" "this" {
  for_each            = local.alarms
  alarm_name          = "${local.name}-${each.key}"
  alarm_description   = each.value.text
  namespace           = each.value.namespace
  metric_name         = each.value.metric
  dimensions          = each.value.dimensions
  statistic           = each.key == "lost-work" ? "Maximum" : "Sum"
  comparison_operator = "GreaterThanThreshold"
  threshold           = each.value.above
  period              = each.value.minutes * 60
  evaluation_periods  = 1
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alarms.arn]
}

resource "aws_budgets_budget" "monthly" {
  name         = local.name
  budget_type  = "COST"
  limit_amount = tostring(var.monthly_budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  dynamic "notification" {
    for_each = { ACTUAL = 80, FORECASTED = 100 }
    content {
      notification_type          = notification.key
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value
      threshold_type             = "PERCENTAGE"
      subscriber_email_addresses = [var.alarm_email]
    }
  }
}
