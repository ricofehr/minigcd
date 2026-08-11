# Values run.sh does not generate. The service account emails arrive from the bootstrap step
# in a generated bootstrap.auto.tfvars, because Terraform cannot create service accounts
# against an endpoint override — see modules/iam/main.tf.

project_id = "s3ns:threetier-large"

environment = "dev"
