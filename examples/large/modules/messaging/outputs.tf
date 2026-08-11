output "topic_name" {
  description = "Topic the application tier publishes to."
  value       = google_pubsub_topic.events.name
}

output "subscription_name" {
  description = "Subscription the GKE workloads consume."
  value       = google_pubsub_subscription.workloads.name
}

output "dead_letter_topic_name" {
  description = "Where messages go after max_delivery_attempts."
  value       = google_pubsub_topic.dead_letter.name
}
