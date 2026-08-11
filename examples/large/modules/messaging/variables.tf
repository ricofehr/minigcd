variable "name_prefix" {
  description = "Prefix for every resource name in this deployment."
  type        = string
}

variable "crypto_key_id" {
  description = "CMEK encrypting messages at rest."
  type        = string
}

variable "publisher_service_account_email" {
  description = "Identity allowed to publish — the application scale set."
  type        = string
}

variable "subscriber_service_account_email" {
  description = "Identity allowed to subscribe — the GKE workloads."
  type        = string
}

variable "project_number" {
  description = "Project number; the Pub/Sub service agent address is built from it."
  type        = string
}

variable "service_agent_domain" {
  description = "Domain Google-managed service agents live under in this universe."
  type        = string
  default     = "s3ns.iam.gserviceaccount.com"
}

variable "ack_deadline_seconds" {
  description = "How long a subscriber has to acknowledge a message."
  type        = number
  default     = 30
}

variable "message_retention_duration" {
  description = "How long unacknowledged messages are kept."
  type        = string
  default     = "604800s" # 7 days
}

variable "max_delivery_attempts" {
  description = "Deliveries before a message goes to the dead-letter topic."
  type        = number
  default     = 5
}

variable "labels" {
  description = "Labels applied to topics and subscriptions."
  type        = map(string)
  default     = {}
}
