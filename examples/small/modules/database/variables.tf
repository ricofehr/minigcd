variable "name_prefix" {
  description = "Prefix for every resource name in this deployment."
  type        = string
}

variable "region" {
  description = "Cloud de Confiance has exactly one: u-france-east1."
  type        = string
}

variable "database_version" {
  description = "MySQL or PostgreSQL. Cloud SQL for SQL Server is not offered."
  type        = string

  validation {
    condition     = can(regex("^(POSTGRES|MYSQL)_", var.database_version))
    error_message = "Cloud SQL for SQL Server is not available in Cloud de Confiance."
  }
}

variable "tier" {
  description = "Cloud SQL machine type; only the performance-optimized C3 tiers exist."
  type        = string

  validation {
    condition     = startswith(var.tier, "db-perf-optimized-C-")
    error_message = "Only db-perf-optimized-C-* tiers are offered in Cloud de Confiance."
  }
}

variable "disk_size_gb" {
  description = "Data disk size, on Hyperdisk Balanced."
  type        = number
}

variable "availability_type" {
  description = "ZONAL or REGIONAL. REGIONAL spreads across the three u-france-east1 zones."
  type        = string
  default     = "ZONAL"
}

variable "retained_backups" {
  description = "How many automated backups to keep."
  type        = number
  default     = 7
}

variable "database_name" {
  description = "Name of the application database."
  type        = string
}

variable "project_id" {
  description = "Project allowed to create a Private Service Connect endpoint."
  type        = string
}

variable "app_service_account_email" {
  description = "Service account granted IAM database authentication."
  type        = string
}
