output "cluster_name" {
  description = "Name of the Autopilot cluster."
  value       = google_container_cluster.main.name
}

output "endpoint" {
  description = "Control-plane address. Nothing serves the Kubernetes API in the emulator."
  value       = google_container_cluster.main.endpoint
}
