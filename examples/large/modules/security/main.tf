# Keys and artifacts.
#
# SOFTWARE is the only protection level in Cloud de Confiance: Cloud HSM and external key
# management are both absent, which also means generateRandomBytes is refused. Rotation is
# still worth setting — it is the part of key hygiene that does not depend on an HSM.

resource "google_kms_key_ring" "main" {
  name     = "${var.name_prefix}-keyring"
  location = var.region
}

resource "google_kms_crypto_key" "data" {
  name            = "${var.name_prefix}-data-key"
  key_ring        = google_kms_key_ring.main.id
  purpose         = "ENCRYPT_DECRYPT"
  rotation_period = var.rotation_period

  version_template {
    algorithm        = "GOOGLE_SYMMETRIC_ENCRYPTION"
    protection_level = "SOFTWARE"
  }

  lifecycle {
    prevent_destroy = false
  }
}

# Artifact Registry in Cloud de Confiance is standard repositories only — remote and virtual
# repositories do not exist, nor do cleanup policies — and the formats are Docker, Apt and Yum.
resource "google_artifact_registry_repository" "images" {
  repository_id = "${var.name_prefix}-images"
  location      = var.region
  format        = "DOCKER"
  description   = "Container images for the application and workload tiers."
  kms_key_name  = google_kms_crypto_key.data.id
  labels        = var.labels
}

# Pull-only. Nothing in this deployment pushes; CI would get a separate writer identity.
resource "google_artifact_registry_repository_iam_member" "readers" {
  for_each = toset(var.reader_service_account_emails)

  repository = google_artifact_registry_repository.images.name
  location   = var.region
  role       = "roles/artifactregistry.reader"
  member     = "serviceAccount:${each.value}"
}

# A customer-managed key is not usable until the *service agent* of each consuming product is
# allowed to use it — a resource that names a CMEK it cannot decrypt with fails at create.
# These are Google-managed identities, one per product, derived from the project number.
#
# The number arrives as an input rather than from `data "google_project"`: the emulator serves
# that read, but the provider then stalls in the same billing and quota wait that blocks the
# `google_project` resource, so run.sh fetches it instead.
locals {
  service_agents = {
    pubsub           = "service-${var.project_number}@gcp-sa-pubsub.${var.service_agent_domain}"
    container        = "service-${var.project_number}@container-engine-robot.${var.service_agent_domain}"
    artifactregistry = "service-${var.project_number}@gcp-sa-artifactregistry.${var.service_agent_domain}"
  }
}

resource "google_kms_crypto_key_iam_member" "service_agents" {
  for_each = local.service_agents

  crypto_key_id = google_kms_crypto_key.data.id
  role          = "roles/cloudkms.cryptoKeyEncrypterDecrypter"
  member        = "serviceAccount:${each.value}"
}
