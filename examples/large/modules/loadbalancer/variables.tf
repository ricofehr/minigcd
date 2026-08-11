variable "name_prefix" {
  description = "Prefix for every resource name in this deployment."
  type        = string
}

variable "region" {
  description = "Cloud de Confiance has exactly one: u-france-east1."
  type        = string
}

variable "network_id" {
  description = "Self-link of the VPC the forwarding rule lives in."
  type        = string
}

variable "instance_group_id" {
  description = "Self-link of the instance group serving traffic."
  type        = string
}

variable "app_port" {
  description = "Port the backends listen on."
  type        = number
}

variable "health_check_path" {
  description = "Path the health check probes."
  type        = string
  default     = "/healthz"
}

variable "tls_private_key" {
  description = "PEM private key for the self-managed certificate."
  type        = string
  sensitive   = true
}

variable "tls_certificate" {
  description = "PEM certificate chain for the self-managed certificate."
  type        = string
}

variable "denied_source_ranges" {
  description = "Source ranges Cloud Armor rejects outright."
  type        = list(string)
  default     = []
}

variable "rate_limit_count" {
  description = "Requests allowed per client within the interval."
  type        = number
  default     = 100
}

variable "rate_limit_interval_sec" {
  description = "Window the rate limit counts over."
  type        = number
  default     = 60
}

variable "ban_duration_sec" {
  description = "How long a client stays banned after exceeding the threshold."
  type        = number
  default     = 300
}

variable "labels" {
  description = "Labels applied to the load balancer's address."
  type        = map(string)
  default     = {}
}
