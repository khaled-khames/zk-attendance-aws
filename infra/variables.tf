variable "region" {
  description = "AWS region for data and compute. Switch to the Saudi region when customer data is real."
  type        = string
  default     = "eu-north-1"
}

variable "name" {
  description = "Prefix for every resource."
  type        = string
  default     = "zk-attendance"
}

variable "domain_name" {
  description = "Optional custom domain (e.g. attendance.khaledkhames.com). Empty = CloudFront default domain."
  type        = string
  default     = ""
}

variable "acm_certificate_arn" {
  description = "Optional ACM certificate in us-east-1 for domain_name (validated beforehand)."
  type        = string
  default     = ""
}

variable "simulator_enabled" {
  description = "Run the device simulator on a schedule so the demo is always live."
  type        = bool
  default     = true
}

variable "simulator_rate_minutes" {
  description = "Minutes between simulator runs."
  type        = number
  default     = 5
}

variable "ingest_max_concurrency" {
  description = "Reserved concurrency for the device endpoint: caps cost if someone floods it. 0 = unreserved. New AWS accounts often have a total limit of 10, which leaves no room to reserve; raise the quota first."
  type        = number
  default     = 0
}

variable "log_retention_days" {
  type    = number
  default = 14
}
