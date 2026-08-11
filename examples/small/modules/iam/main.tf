# Least-privilege project bindings for the application's service account.
#
# The service account itself is created by run.sh, not here: `google_service_account` is a
# handwritten resource on the provider's shared IAM client, which rebuilds its base path from
# the universe domain and discards `iam_custom_endpoint` — so the request would leave the
# machine for the real iam.s3nsapis.fr instead of reaching the emulator. Bindings are
# generated resources and behave normally.
#
# There is no owner, editor or viewer here on purpose. Each role is the narrowest one that
# still lets the tier do its job.

resource "google_project_iam_member" "app" {
  for_each = toset(var.app_roles)

  project = var.project_id
  role    = each.value
  member  = "serviceAccount:${var.app_service_account_email}"
}
