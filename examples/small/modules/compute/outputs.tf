output "instance_group_id" {
  description = "Self-link of the group a load-balancer backend points at."
  value       = google_compute_instance_group.app.self_link
}

output "instance_name" {
  description = "Name of the application instance."
  value       = google_compute_instance.app.name
}

output "internal_ip" {
  description = "The instance's only address; it has no external one."
  value       = google_compute_instance.app.network_interface[0].network_ip
}
