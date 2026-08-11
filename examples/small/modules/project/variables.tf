variable "project_id" {
  description = "Project id, carrying the s3ns: universe prefix."
  type        = string

  validation {
    condition     = startswith(var.project_id, "s3ns:")
    error_message = "Cloud de Confiance project ids are prefixed with 's3ns:'."
  }
}

variable "services" {
  description = "APIs to enable, as s3nsapis.fr service names."
  type        = list(string)
}
