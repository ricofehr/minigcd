# Project bootstrap.
#
# The project resource itself is deliberately absent: `google_project` is a handwritten
# resource whose creation state machine waits on billing and quota services Cloud de Confiance
# does not expose, so it never completes against the emulator. run.sh creates the project
# before Terraform runs, which is also how it works on real Cloud de Confiance.
#
# What is left is the part that does belong in Terraform, and that Cloud de Confiance is
# stricter about than Google Cloud: an API that Service Usage has not enabled refuses every
# call, so this module is what the rest of the configuration depends on.

resource "google_project_service" "enabled" {
  for_each = toset(var.services)

  project = var.project_id
  service = each.value

  # Tearing down the example removes its resources, not the project's API catalogue.
  disable_on_destroy = false
}
