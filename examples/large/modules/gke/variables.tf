variable "name_prefix" {
  description = "Prefix for every resource name in this deployment."
  type        = string
}

variable "region" {
  description = "Cloud de Confiance has exactly one: u-france-east1."
  type        = string
}

variable "network_name" {
  description = "Name of the VPC the cluster attaches to."
  type        = string
}

variable "subnetwork_id" {
  description = "Self-link of the subnet the cluster attaches to."
  type        = string
}

variable "release_channel" {
  description = "STABLE or REGULAR. The Rapid channel is not offered in Cloud de Confiance."
  type        = string
  default     = "REGULAR"

  validation {
    condition     = contains(["STABLE", "REGULAR"], var.release_channel)
    error_message = "Only the Stable and Regular channels exist in Cloud de Confiance."
  }
}

variable "master_cidr" {
  description = "Range for the control plane's private endpoint."
  type        = string
}

variable "master_authorized_networks" {
  description = "Networks allowed to reach the control plane."
  type = list(object({
    cidr_block   = string
    display_name = string
  }))
}

variable "crypto_key_id" {
  description = "CMEK encrypting application-layer secrets in etcd."
  type        = string
}

variable "labels" {
  description = "Labels applied to the cluster."
  type        = map(string)
  default     = {}
}
