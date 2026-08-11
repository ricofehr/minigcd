variable "name_prefix" {
  description = "Prefix for every resource name in this deployment."
  type        = string
}

variable "region" {
  description = "Cloud de Confiance has exactly one: u-france-east1."
  type        = string
}

variable "rotation_period" {
  description = "How often the key gets a new primary version."
  type        = string
  default     = "7776000s" # 90 days
}

variable "reader_service_account_emails" {
  description = "Identities allowed to pull images."
  type        = list(string)
}

variable "project_number" {
  description = "Project number; every Google-managed service agent address is built from it."
  type        = string
}

variable "service_agent_domain" {
  description = "Domain Google-managed service agents live under in this universe."
  type        = string
  default     = "s3ns.iam.gserviceaccount.com"
}

variable "labels" {
  description = "Labels applied to the repository."
  type        = map(string)
  default     = {}
}
