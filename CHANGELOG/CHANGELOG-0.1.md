# v0.1.0

## Changes by Kind

### Improvement

- Emulate the S3NS Cloud de Confiance catalog on one port: Resource Manager, IAM, STS, Service Usage, API Keys, Cloud Storage, Pub/Sub (REST and gRPC), BigQuery on DuckDB, Cloud Logging and Cloud Monitoring
- Refuse locally what S3NS refuses in production (multi-region locations, project ids without the `s3ns:` prefix, off-catalog products, APIs not enabled), relaxed with `MINIS3NS_PARITY=warn|off`
- Attach by endpoint override with generated Terraform and gcloud config, or opt in to a transparent mode serving `https://*.s3nsapis.fr` from a name-constrained local CA
- Ship the `minis3ns` CLI (`serve`, `catalog`, `doctor`, `env`, `ca`, `dns`, `tf-provider`, `gcloud-config`, `seed`), the `s3nslocal` wrapper, a control plane, a Dockerfile and a compose file
