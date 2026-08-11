output "crypto_key_id" {
  description = "Self-link of the CMEK other modules encrypt with."
  value       = google_kms_crypto_key.data.id

  # Consumers must not name the key before its service agents may use it, or the resource
  # that names it fails at create.
  depends_on = [google_kms_crypto_key_iam_member.service_agents]
}

output "key_ring_id" {
  description = "Self-link of the key ring."
  value       = google_kms_key_ring.main.id
}

output "repository_id" {
  description = "Self-link of the Docker repository."
  value       = google_artifact_registry_repository.images.id
}
