variable "environment" {
  type    = string
  default = "prod"
  validation {
    condition     = can(regex("^[a-z][a-z0-9]{1,9}$", var.environment))
    error_message = "Use 2 to 10 small letters or digits."
  }
}

variable "region" {
  description = "Choose the region of your database, because every question asks it several times. Singapore for Neon, ap-south-1 (Mumbai) for Lakebase."
  type        = string
  default     = "ap-southeast-1"
}

variable "alarm_email" {
  description = "Gets a message when something breaks or becomes expensive. AWS asks this address to confirm first."
  type        = string
  sensitive   = true # the plan appears on GitHub
}

variable "images" {
  description = "Container images with their digest: api answers people, tasks also contains the agents that write plans."
  type        = object({ api = string, tasks = string })
  validation {
    condition     = alltrue([for image in values(var.images) : strcontains(image, "@sha256:")])
    error_message = "Name the images with a digest. A tag could point to another program tomorrow."
  }
}

variable "engine_zip" {
  description = "The Java rules engine, built with: ./mvnw -Plambda package"
  type        = string
  default     = "../../services/rules-engine/target/rules-engine-lambda.zip"
}

variable "release" {
  description = "Git commit of this version. It appears in logs and separates cached answers."
  type        = string
}

variable "llm_provider" {
  description = "bedrock for Claude, or offline for answers from rules and templates. Offline needs no model access and costs nothing."
  type        = string
  default     = "bedrock"
  validation {
    condition     = contains(["bedrock", "offline"], var.llm_provider)
    error_message = "Use bedrock or offline."
  }
}

variable "llm_model" {
  description = "An inference profile. global.* may calculate in any region. In Mumbai, in.* keeps questions in India for 10 % more."
  type        = string
  default     = "global.anthropic.claude-haiku-5-5"
  validation {
    condition     = can(regex("^[a-z]+\\.anthropic\\.claude-[a-z]+-([5-9]|4-[7-9])", var.llm_model))
    error_message = "Name a profile of Claude 4.7 or newer, for example global.anthropic.claude-haiku-5-5. Our library speaks a version of the API that older models on Bedrock do not know."
  }
}

variable "daily_budget_usd" {
  description = "When all users together have spent this much on models in one day, templates answer until midnight (UTC)."
  type        = number
  default     = 2
}

variable "monthly_budget_usd" {
  description = "AWS sends a mail at 80 % of this amount, and when the forecast is above it. It does not switch anything off."
  type        = number
  default     = 30
}

variable "daily_question_limit" {
  description = "Questions per user and day"
  type        = number
  default     = 40
}

variable "allow_signup" {
  type    = bool
  default = true
}

variable "snap_start" {
  description = "The API answers its first request in about a second instead of eight. Costs about 7 dollars a month."
  type        = bool
  default     = false
}

variable "max_concurrency" {
  description = "Most instances at the same time. New AWS accounts have a limit of 10 and cannot reserve any, so -1 is the default. With the normal limit of 1,000, choose 20 for the API."
  type        = object({ api = number, engine = number })
  default     = { api = -1, engine = -1 }
}

variable "domain_names" {
  type    = list(string)
  default = []
}

variable "certificate_arn" {
  description = "Certificate for your own names, from the region us-east-1"
  type        = string
  default     = null
  validation {
    condition     = (length(var.domain_names) == 0) == (var.certificate_arn == null)
    error_message = "Your own names need a certificate, and a certificate needs names."
  }
}

variable "permissions_boundary" {
  description = "Output permissions_boundary of the bootstrap"
  type        = string
  default     = null
}
