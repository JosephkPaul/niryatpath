output "bucket" {
  value = aws_s3_bucket.files.id
}

output "distribution_id" {
  value = aws_cloudfront_distribution.this.id
}

output "distribution_arn" {
  value = aws_cloudfront_distribution.this.arn
}

output "address" {
  value = "https://${try(var.domain_names[0], aws_cloudfront_distribution.this.domain_name)}"
}
