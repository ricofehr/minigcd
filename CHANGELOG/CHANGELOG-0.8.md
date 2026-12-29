# v0.8.0

## Changes by Kind

### Improvement

- Emulate Cloud Run v2, Secret Manager (global and regional), Filestore, Managed Airflow, Storage Transfer, Essential Contacts and Cloud Quotas, which answered 501 before
- Add sixteen parity rules for these products, checked against the S3NS differences pages
- Emit the eight new endpoints from `tf-provider` and `gcloud-config`
- Apply the Service Usage gate to routes that carry the project inside a resource name (Cloud KMS, Artifact Registry, Organization Policy and others), and write the `--persist` snapshot with mode 0600
