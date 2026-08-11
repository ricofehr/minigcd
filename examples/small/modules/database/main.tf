# The data tier.
#
# Cloud SQL is where Cloud de Confiance diverges most from Google Cloud, and all of it is
# load-bearing here: SQL Server does not exist, Enterprise edition does not exist (only
# Enterprise Plus), the machine shapes are the performance-optimized C3 tiers and nothing
# else, and storage is Hyperdisk — PD_SSD and PD_HDD are gone.

resource "google_sql_database_instance" "primary" {
  name             = "${var.name_prefix}-db"
  region           = var.region
  database_version = var.database_version

  # The example has to be able to tear itself down. Turn this on for anything real.
  deletion_protection = false

  settings {
    tier              = var.tier
    edition           = "ENTERPRISE_PLUS"
    disk_type         = "HYPERDISK_BALANCED"
    disk_size         = var.disk_size_gb
    disk_autoresize   = true
    availability_type = var.availability_type

    backup_configuration {
      enabled = true
      # Point-in-time recovery is what turns a nightly backup into a recovery objective
      # measured in minutes.
      point_in_time_recovery_enabled = true
      start_time                     = "03:00"
      location                       = var.region
      transaction_log_retention_days = 7

      backup_retention_settings {
        retained_backups = var.retained_backups
        retention_unit   = "COUNT"
      }
    }

    ip_configuration {
      # No public IP at all. Note what is *not* here: `private_network`, the private services
      # access model Google Cloud uses, does not exist in Cloud de Confiance. Private
      # connectivity is Private Service Connect, and the consumer creates the endpoint that
      # reaches the service attachment this instance publishes.
      ipv4_enabled = false
      ssl_mode     = "ENCRYPTED_ONLY"

      # This publishes a service attachment; it does not connect anything to it. A real
      # deployment also needs a consumer endpoint — an internal address and a forwarding rule
      # in the client VPC targeting psc_service_attachment_link. minis3ns has no data plane,
      # so an instance with no endpoint looks exactly like one with a working endpoint.
      psc_config {
        psc_enabled               = true
        allowed_consumer_projects = [var.project_id]
      }
    }

    database_flags {
      name  = "log_min_duration_statement"
      value = "1000"
    }

    # Without this flag the CLOUD_IAM_SERVICE_ACCOUNT user below is refused, and the
    # deployment quietly falls back to a password nobody wanted to store.
    database_flags {
      name  = "cloudsql.iam_authentication"
      value = "on"
    }
  }
}

resource "google_sql_database" "app" {
  name     = var.database_name
  instance = google_sql_database_instance.primary.name
}

# IAM database authentication in Cloud de Confiance covers service accounts only — a
# CLOUD_IAM_USER or CLOUD_IAM_GROUP is refused — so the application authenticates as the
# same identity the VM runs as, and no password is stored anywhere.
resource "google_sql_user" "app" {
  # Cloud SQL names an IAM service-account user by its email minus the trailing
  # `.gserviceaccount.com`, and nothing more — trimming the whole domain leaves a name the
  # IAM principal never maps onto, so every connection is refused.
  name     = trimsuffix(var.app_service_account_email, ".gserviceaccount.com")
  instance = google_sql_database_instance.primary.name
  type     = "CLOUD_IAM_SERVICE_ACCOUNT"
}
