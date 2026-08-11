variable "name_prefix" {
  description = "Prefix for every resource name in this deployment."
  type        = string
}

variable "region" {
  description = "Cloud de Confiance has exactly one: u-france-east1."
  type        = string
}

variable "app_cidr" {
  description = "Range for the application subnet."
  type        = string
}

variable "proxy_cidr" {
  description = "Range for the regional load balancer's proxy-only subnet."
  type        = string
}

variable "app_tag" {
  description = "Network tag the firewall rules target."
  type        = string
}

variable "app_port" {
  description = "Port the application listens on."
  type        = number
}

variable "gke_master_cidr" {
  description = "Range of the GKE control plane's private endpoint."
  type        = string
}

variable "health_check_cidrs" {
  description = "Source ranges of the health-check probers."
  type        = list(string)
  default     = ["35.191.0.0/16", "130.211.0.0/22"]
}

variable "router_asn" {
  description = "Private ASN for the Cloud Router that carries Cloud NAT."
  type        = number
  default     = 64514
}
