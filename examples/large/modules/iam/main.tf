# Least-privilege project bindings, one set per tier.
#
# The service accounts themselves are created by run.sh, not here: `google_service_account` is
# a handwritten resource on the provider's shared IAM client, which rebuilds its base path
# from the universe domain and discards `iam_custom_endpoint` — so the request would leave the
# machine for the real iam.s3nsapis.fr instead of reaching the emulator. Bindings are
# generated resources and behave normally.
#
# Two identities rather than one is the point of the split: the VM tier can publish to Pub/Sub
# and reach Cloud SQL, the GKE tier can consume and decrypt, and neither can do the other's
# job. No basic roles anywhere — the variable validation refuses them.

locals {
  bindings = merge(
    { for role in var.app_roles : "app:${role}" => {
      role   = role
      member = var.app_service_account_email
    } },
    { for role in var.workload_roles : "workload:${role}" => {
      role   = role
      member = var.workload_service_account_email
    } },
  )
}

resource "google_project_iam_member" "tiers" {
  for_each = local.bindings

  project = var.project_id
  role    = each.value.role
  member  = "serviceAccount:${each.value.member}"
}
