variable "project_id" {
  description = "Project id, carrying the s3ns: universe prefix. Created by run.sh."
  type        = string
}

variable "app_service_account_email" {
  description = "Application service account, created by run.sh — see modules/iam."
  type        = string
}

variable "environment" {
  description = "Environment name, used in resource names and labels."
  type        = string
  default     = "dev"
}

variable "name_prefix" {
  description = "Prefix for every resource name."
  type        = string
  default     = "small"
}

variable "region" {
  description = "Cloud de Confiance has exactly one region."
  type        = string
  default     = "u-france-east1"
}

variable "zone" {
  description = "One of u-france-east1-a, -b or -c."
  type        = string
  default     = "u-france-east1-a"
}

variable "app_cidr" {
  description = "Range for the application subnet."
  type        = string
  default     = "10.20.0.0/24"
}

variable "proxy_cidr" {
  description = "Range for the load balancer's proxy-only subnet."
  type        = string
  default     = "10.20.1.0/24"
}

variable "app_tag" {
  description = "Network tag the firewall rules target."
  type        = string
  default     = "small-app"
}

variable "app_port" {
  description = "Port the application listens on."
  type        = number
  default     = 8080
}

variable "machine_type" {
  description = "Machine type; C4, C3, M3 and A3 are the whole catalogue."
  type        = string
  default     = "c3-standard-4"
}

variable "boot_image_family" {
  description = "Boot image family for the application VM."
  type        = string
  default     = "debian-12"
}

variable "boot_image_project" {
  description = "Project publishing the boot image family; S3NS documents the s3ns-system: form."
  type        = string
  default     = "s3ns-system:debian-cloud"
}

variable "boot_disk_gb" {
  description = "Boot disk size, on Hyperdisk Balanced."
  type        = number
  default     = 50
}

variable "database_version" {
  description = "MySQL or PostgreSQL; SQL Server is not offered."
  type        = string
  default     = "POSTGRES_16"
}

variable "database_tier" {
  description = "Only the performance-optimized C3 tiers exist."
  type        = string
  default     = "db-perf-optimized-C-4"
}

variable "database_disk_gb" {
  description = "Data disk size, on Hyperdisk Balanced."
  type        = number
  default     = 100
}

variable "database_name" {
  description = "Name of the application database."
  type        = string
  default     = "app"
}
