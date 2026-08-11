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

variable "labels" {
  description = "Labels applied to the load balancer's address."
  type        = map(string)
  default     = {}
}
