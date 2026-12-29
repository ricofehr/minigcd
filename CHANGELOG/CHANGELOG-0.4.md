# v0.4.0

## Changes by Kind

### Improvement

- Emulate Workforce and Workload Identity Federation: pools and providers, with soft delete and undelete; OIDC client secrets are kept as a thumbprint only, never echoed
- Refuse a workforce provider that does not map `google.posix_username`, which S3NS needs for SSH
- Resolve the STS exchange audience against a real pool, including the project-number form of workload credential files
- Emit from `tf-provider` the three IAM endpoint arguments the provider reads
