output "external_ip" {
  description = "Address the load balancer answers on."
  value       = google_compute_address.lb.address
}

output "url" {
  description = "Where the application is exposed."
  value       = "https://${google_compute_address.lb.address}"
}

output "security_policy_name" {
  description = "Name of the Cloud Armor policy attached to the backend service."
  value       = google_compute_region_security_policy.app.name
}

output "backend_service_id" {
  description = "Self-link of the regional backend service."
  value       = google_compute_region_backend_service.app.id
}
