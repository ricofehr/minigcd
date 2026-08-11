output "application_url" {
  description = "Where the load balancer exposes the application, behind Cloud Armor."
  value       = module.loadbalancer.url
}

output "security_policy" {
  description = "Cloud Armor policy attached to the backend service."
  value       = module.loadbalancer.security_policy_name
}

output "instance_group_manager" {
  description = "The scale set serving traffic."
  value       = module.compute.instance_group_manager_name
}

output "database_connection_name" {
  description = "project:region:instance for the primary."
  value       = module.database.connection_name
}

output "database_replica_connection_name" {
  description = "project:region:instance for the read replica."
  value       = module.database.replica_connection_name
}

output "gke_cluster" {
  description = "The Autopilot cluster. Nothing serves its Kubernetes API in the emulator."
  value       = module.gke.cluster_name
}

output "pubsub_topic" {
  description = "Topic the VM tier publishes to."
  value       = module.messaging.topic_name
}

output "pubsub_subscription" {
  description = "Subscription the cluster consumes."
  value       = module.messaging.subscription_name
}

output "artifact_repository" {
  description = "Docker repository both tiers pull from."
  value       = module.security.repository_id
}

output "network" {
  description = "The VPC every tier sits in."
  value       = module.network.network_name
}
