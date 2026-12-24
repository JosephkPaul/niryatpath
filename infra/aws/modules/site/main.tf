# One address for everything: files come from a private bucket, and /api from the function. So there is no CORS, and the
# session cookie is a first-party cookie.

locals {
  files = "files"
  api   = "api"
}

resource "aws_s3_bucket" "files" {
  bucket_prefix = "${var.name}-web-"
  force_destroy = true # the build can always be uploaded again
}

resource "aws_s3_bucket_public_access_block" "files" {
  bucket                  = aws_s3_bucket.files.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

data "aws_iam_policy_document" "files" {
  statement {
    sid       = "OnlyOurDistribution"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.files.arn}/*"]
    principals {
      type        = "Service"
      identifiers = ["cloudfront.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "AWS:SourceArn"
      values   = [aws_cloudfront_distribution.this.arn]
    }
  }
}

resource "aws_s3_bucket_policy" "files" {
  bucket = aws_s3_bucket.files.id
  policy = data.aws_iam_policy_document.files.json
}

resource "aws_cloudfront_origin_access_control" "this" {
  for_each                          = { (local.files) = "s3", (local.api) = "lambda" }
  name                              = "${var.name}-${each.key}"
  origin_access_control_origin_type = each.value
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

resource "aws_cloudfront_function" "this" {
  for_each = toset(["pages", "visitor"])
  name     = "${var.name}-${each.key}"
  runtime  = "cloudfront-js-2.0"
  code     = file("${path.module}/${each.key}.js")
}

data "aws_cloudfront_cache_policy" "this" {
  for_each = toset(["CachingOptimized", "CachingDisabled"])
  name     = "Managed-${each.key}"
}

data "aws_cloudfront_origin_request_policy" "everything_but_host" {
  name = "Managed-AllViewerExceptHostHeader" # a function URL only answers to its own name
}

resource "aws_cloudfront_response_headers_policy" "files" {
  name = "${var.name}-files"
  security_headers_config {
    content_security_policy {
      content_security_policy = join("; ", [
        "default-src 'self'", "img-src 'self' data:", "style-src 'self' 'unsafe-inline'", "frame-ancestors 'none'",
        "base-uri 'self'", "form-action 'self'",
      ])
      override = true
    }
    content_type_options {
      override = true
    }
    frame_options {
      frame_option = "DENY"
      override     = true
    }
    referrer_policy {
      referrer_policy = "strict-origin-when-cross-origin"
      override        = true
    }
    strict_transport_security {
      access_control_max_age_sec = 31536000
      override                   = true
    }
  }
}

resource "aws_cloudfront_distribution" "this" {
  comment             = var.name
  enabled             = true
  is_ipv6_enabled     = true
  http_version        = "http2and3"
  default_root_object = "index.html"
  aliases             = var.domain_names
  price_class         = "PriceClass_200" # the cheapest class that has places in India

  origin {
    origin_id                = local.files
    domain_name              = aws_s3_bucket.files.bucket_regional_domain_name
    origin_access_control_id = aws_cloudfront_origin_access_control.this[local.files].id
  }

  origin {
    origin_id                = local.api
    domain_name              = trimsuffix(trimprefix(var.api_url, "https://"), "/")
    origin_access_control_id = aws_cloudfront_origin_access_control.this[local.api].id
    custom_origin_config {
      http_port              = 80
      https_port             = 443
      origin_protocol_policy = "https-only"
      origin_ssl_protocols   = ["TLSv1.2"]
      origin_read_timeout    = 60 # the longest pause between two words of the assistant
    }
  }

  default_cache_behavior {
    target_origin_id           = local.files
    allowed_methods            = ["GET", "HEAD"]
    cached_methods             = ["GET", "HEAD"]
    viewer_protocol_policy     = "redirect-to-https"
    compress                   = true
    cache_policy_id            = data.aws_cloudfront_cache_policy.this["CachingOptimized"].id
    response_headers_policy_id = aws_cloudfront_response_headers_policy.files.id
    function_association {
      event_type   = "viewer-request"
      function_arn = aws_cloudfront_function.this["pages"].arn
    }
  }

  ordered_cache_behavior {
    path_pattern             = "/api/*"
    target_origin_id         = local.api
    allowed_methods          = ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"]
    cached_methods           = ["GET", "HEAD"]
    viewer_protocol_policy   = "https-only"
    compress                 = false # the API compresses its answers, and a stream must not wait for a buffer
    cache_policy_id          = data.aws_cloudfront_cache_policy.this["CachingDisabled"].id
    origin_request_policy_id = data.aws_cloudfront_origin_request_policy.everything_but_host.id
    function_association {
      event_type   = "viewer-request"
      function_arn = aws_cloudfront_function.this["visitor"].arn
    }
  }

  viewer_certificate {
    cloudfront_default_certificate = var.certificate_arn == null
    acm_certificate_arn            = var.certificate_arn
    minimum_protocol_version       = var.certificate_arn == null ? "TLSv1" : "TLSv1.2_2021"
    ssl_support_method             = var.certificate_arn == null ? null : "sni-only"
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }
}
