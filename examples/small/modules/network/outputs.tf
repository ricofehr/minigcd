output "network_id" {
  description = "Self-link of the VPC."
  value       = google_compute_network.vpc.id
}

output "network_name" {
  description = "Name of the VPC."
  value       = google_compute_network.vpc.name
}

output "subnetwork_id" {
  description = "Self-link of the application subnet."
  value       = google_compute_subnetwork.app.id
}

output "proxy_subnetwork_id" {
  description = "Self-link of the proxy-only subnet the regional load balancer runs on."
  value       = google_compute_subnetwork.proxy.id
}
