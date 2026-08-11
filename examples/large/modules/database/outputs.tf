output "instance_name" {
  description = "Name of the primary Cloud SQL instance."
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

output "replica_name" {
  description = "Name of the read replica."
  value       = google_sql_database_instance.replica.name
}

output "replica_connection_name" {
  description = "Connection name of the read replica, for read-only traffic."
  value       = google_sql_database_instance.replica.connection_name
}

output "database_name" {
  description = "Name of the application database."
  value       = google_sql_database.app.name
}
