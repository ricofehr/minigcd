variable "name_prefix" {
  description = "Prefix for every resource name in this deployment."
  type        = string
}

variable "zone" {
  description = "One of u-france-east1-a, -b or -c."
  type        = string
}

variable "instance_count" {
  description = "Size of the scale set."
  type        = number
}

variable "machine_type" {
  description = "Machine type. Cloud de Confiance offers C3, M3 and one Edge A3 only."
  type        = string

  validation {
    condition     = can(regex("^(c3|m3|a3)-", var.machine_type))
    error_message = "Only the C3, M3 and Edge A3 series exist in Cloud de Confiance."
  }
}

variable "boot_image_family" {
  description = "Boot image family. Arm image families are not available in Cloud de Confiance."
  type        = string
}

variable "boot_image_project" {
  description = "Project publishing the boot image family."
  type        = string
}

variable "boot_disk_gb" {
  description = "Boot disk size, on Hyperdisk Balanced."
  type        = number
}

variable "network_name" {
  description = "Name of the VPC the instances attach to."
  type        = string
}

variable "subnetwork_id" {
  description = "Self-link of the subnet the instances attach to."
  type        = string
}

variable "service_account_email" {
  description = "Service account the instances run as."
  type        = string
}

variable "app_tag" {
  description = "Network tag the firewall rules target."
  type        = string
}

variable "app_port" {
  description = "Port the application listens on, published as the named port 'http'."
  type        = number
}

variable "labels" {
  description = "Labels applied to the instance template."
  type        = map(string)
  default     = {}
}
