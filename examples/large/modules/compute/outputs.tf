output "instance_group_id" {
  description = "Self-link of the group a load-balancer backend points at."
  value       = google_compute_instance_group_manager.app.instance_group
}

output "instance_group_manager_name" {
  description = "Name of the managed instance group."
  value       = google_compute_instance_group_manager.app.name
}

output "instance_template_name" {
  description = "Name of the instance template the group runs."
  value       = google_compute_instance_template.app.name
}
