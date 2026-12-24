variable "name" {
  type = string
}

variable "description" {
  type = string
}

variable "image" {
  description = "Container image. Give either this or a zip file."
  type = object({
    uri     = string
    command = list(string)
  })
  default = null
}

variable "zip" {
  description = "Zip file for a managed runtime."
  type = object({
    path    = string
    runtime = string
    handler = string
  })
  default = null
}

variable "memory_mb" {
  description = "Lambda gives one full processor at 1,769 MB, and less below that."
  type        = number
}

variable "timeout_s" {
  type = number
}

variable "environment" {
  description = "Never put a secret here. Secrets belong into the Parameter Store."
  type        = map(string)
  default     = {}
}

variable "permissions" {
  description = "What the function may do, besides writing its log."
  type = map(object({
    actions   = list(string)
    resources = list(string)
  }))
  default = {}
}

variable "permissions_boundary" {
  description = "The most that any role of this project may ever do. Comes from the bootstrap."
  type        = string
  default     = null
}

variable "snap_start" {
  description = "Start new instances from a picture of the memory. Free for Java, about 7 dollars a month for our Python image."
  type        = bool
  default     = false
}

variable "max_concurrency" {
  description = "The most instances at the same time. -1 leaves only the limit of the AWS account."
  type        = number
  default     = -1
}

variable "url" {
  description = "Give the function an address. Only signed requests get in. Null means that only events reach it."
  type = object({
    stream = bool
  })
  default = null
}

variable "log_days" {
  type    = number
  default = 14
}
