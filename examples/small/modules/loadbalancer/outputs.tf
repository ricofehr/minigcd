output "external_ip" {
  description = "Address the load balancer answers on."
  value       = google_compute_address.lb.address
}

output "url" {
  description = "Where the application is exposed."
  value       = "http://${google_compute_address.lb.address}"
}

output "backend_service_id" {
  description = "Self-link of the regional backend service."
  value       = google_compute_region_backend_service.app.id
}
