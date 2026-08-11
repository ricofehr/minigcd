output "app_service_account_email" {
  description = "Passed through so consumers depend on the bindings, not just the address."
  value       = var.app_service_account_email
  depends_on  = [google_project_iam_member.app]
}
