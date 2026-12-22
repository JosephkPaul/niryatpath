output "name" {
  value = aws_lambda_function.this.function_name
}

output "alias" {
  value = aws_lambda_alias.live.name
}

output "alias_arn" {
  value = aws_lambda_alias.live.arn
}

output "version" {
  value = aws_lambda_function.this.version
}

output "url" {
  value = try(aws_lambda_function_url.this[0].function_url, null)
}

output "log_group" {
  value = aws_cloudwatch_log_group.this.name
}

output "environment" {
  description = "For tests: it must never contain a secret."
  value       = var.environment
}

output "authorization" {
  value = try(aws_lambda_function_url.this[0].authorization_type, null)
}

output "invoke_mode" {
  value = try(aws_lambda_function_url.this[0].invoke_mode, null)
}
