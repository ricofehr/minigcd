# Pub/Sub between the VM tier and the GKE tier.
#
# The scale set publishes; the workloads in the cluster subscribe. Keeping the two identities
# apart is the point: neither role is granted at project level, only on the topic and the
# subscription that each tier actually needs.

resource "google_pubsub_topic" "events" {
  name         = "${var.name_prefix}-events"
  kms_key_name = var.crypto_key_id
  labels       = var.labels

  message_retention_duration = var.message_retention_duration
}

# Messages the subscriber could not process after max_delivery_attempts land here instead of
# redelivering forever.
resource "google_pubsub_topic" "dead_letter" {
  name         = "${var.name_prefix}-events-dead-letter"
  kms_key_name = var.crypto_key_id
  labels       = var.labels
}

resource "google_pubsub_subscription" "workloads" {
  name  = "${var.name_prefix}-events-workloads"
  topic = google_pubsub_topic.events.id

  ack_deadline_seconds       = var.ack_deadline_seconds
  message_retention_duration = var.message_retention_duration
  labels                     = var.labels

  dead_letter_policy {
    dead_letter_topic     = google_pubsub_topic.dead_letter.id
    max_delivery_attempts = var.max_delivery_attempts
  }

  retry_policy {
    minimum_backoff = "10s"
    maximum_backoff = "600s"
  }
}

# --- who may do what ---------------------------------------------------------------------

resource "google_pubsub_topic_iam_member" "publisher" {
  topic  = google_pubsub_topic.events.name
  role   = "roles/pubsub.publisher"
  member = "serviceAccount:${var.publisher_service_account_email}"
}

resource "google_pubsub_subscription_iam_member" "subscriber" {
  subscription = google_pubsub_subscription.workloads.name
  role         = "roles/pubsub.subscriber"
  member       = "serviceAccount:${var.subscriber_service_account_email}"
}

# Dead lettering is done by Pub/Sub's own service agent, not by the subscriber: it publishes
# the failed message to the dead-letter topic and acknowledges it on the source subscription.
# Both grants go to that agent, and both are the ones people forget until messages start
# disappearing instead of arriving in the dead-letter topic.
locals {
  pubsub_service_agent = "service-${var.project_number}@gcp-sa-pubsub.${var.service_agent_domain}"
}

resource "google_pubsub_topic_iam_member" "dead_letter_publisher" {
  topic  = google_pubsub_topic.dead_letter.name
  role   = "roles/pubsub.publisher"
  member = "serviceAccount:${local.pubsub_service_agent}"
}

resource "google_pubsub_subscription_iam_member" "dead_letter_subscriber" {
  subscription = google_pubsub_subscription.workloads.name
  role         = "roles/pubsub.subscriber"
  member       = "serviceAccount:${local.pubsub_service_agent}"
}
