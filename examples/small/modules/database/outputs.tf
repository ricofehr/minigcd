output "instance_name" {
  description = "Name of the Cloud SQL instance."
  value       = google_sql_database_instance.primary.name
}

output "connection_name" {
  description = "project:region:instance, what the Cloud SQL connectors take."
  value       = google_sql_database_instance.primary.connection_name
}

output "psc_service_attachment_link" {
  description = "Service attachment a Private Service Connect endpoint targets."
  value       = google_sql_database_instance.primary.psc_service_attachment_link
}

output "database_name" {
  description = "Name of the application database."
  value       = google_sql_database.app.name
}
