output "enabled_services" {
  description = "Enabled API names. Depend on this to order resources behind Service Usage."
  value       = [for service in google_project_service.enabled : service.service]
}
