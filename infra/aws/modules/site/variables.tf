variable "name" {
  type = string
}

variable "api_url" {
  description = "Function URL of the API"
  type        = string
}

variable "domain_names" {
  description = "Your own names, for example [\"app.example.com\"]. Empty means the free cloudfront.net address."
  type        = list(string)
  default     = []
}

variable "certificate_arn" {
  description = "Certificate for your own names. CloudFront only accepts one from the region us-east-1."
  type        = string
  default     = null
}
