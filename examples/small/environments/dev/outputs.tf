output "application_url" {
  description = "Where the load balancer exposes the application."
  value       = module.loadbalancer.url
}

output "instance_name" {
  description = "The application VM."
  value       = module.compute.instance_name
}

output "instance_internal_ip" {
  description = "The VM's only address; it has no external one."
  value       = module.compute.internal_ip
}

output "database_connection_name" {
  description = "project:region:instance, what the Cloud SQL connectors take."
  value       = module.database.connection_name
}

output "database_psc_service_attachment" {
  description = "Private Service Connect attachment; the instance has no public IP."
  value       = module.database.psc_service_attachment_link
}

output "network" {
  description = "The VPC every tier sits in."
  value       = module.network.network_name
}
