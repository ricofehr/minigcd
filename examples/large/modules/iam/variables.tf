variable "project_id" {
  description = "Project the bindings apply to."
  type        = string
}

variable "app_service_account_email" {
  description = "Service account the application scale set runs as."
  type        = string
}

variable "workload_service_account_email" {
  description = "Service account the GKE workloads run as."
  type        = string
}

variable "app_roles" {
  description = "Roles granted to the application service account."
  type        = list(string)

  validation {
    condition = length([
      for role in var.app_roles : role
      if contains(["roles/owner", "roles/editor", "roles/viewer"], role)
    ]) == 0
    error_message = "Basic roles are too broad for a workload identity; grant predefined roles."
  }
}

variable "workload_roles" {
  description = "Roles granted to the GKE workload service account."
  type        = list(string)

  validation {
    condition = length([
      for role in var.workload_roles : role
      if contains(["roles/owner", "roles/editor", "roles/viewer"], role)
    ]) == 0
    error_message = "Basic roles are too broad for a workload identity; grant predefined roles."
  }
}
