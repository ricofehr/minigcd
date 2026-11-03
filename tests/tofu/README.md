# OpenTofu / Terraform fixture

The end-to-end check that matters most: a real IaC tool provisioning against the emulator.

`main.tf` covers all three phases — VPC, subnetwork, firewall, a C3 instance with a Hyperdisk
boot disk, a GKE Autopilot cluster, a bucket, a Pub/Sub topic and a BigQuery dataset, plus a
KMS key ring and key, a private DNS zone, an Artifact Registry repository, a Cloud SQL
instance and database, a regional health check, backend service and Cloud Armor policy, and a
Cloud Router with Cloud NAT. The products of the 2026-10 catalog refresh follow: a Cloud
Run service with Direct VPC egress and its IAM member, a Cloud Run job, a global secret with a
version and a regional secret, a Filestore instance, a Composer 3 environment, a Storage
Transfer agent pool and job, an Essential Contact and a Cloud Quotas preference.

```bash
minis3ns serve &
cd tests/tofu
minis3ns tf-provider --project s3ns:demo-project > provider.tf
tofu init
tofu apply -auto-approve
tofu plan -detailed-exitcode   # must exit 0: no drift
tofu destroy -auto-approve
```

`provider.tf` is generated, not committed — it hard-codes the emulator host and port.

The **no-drift** step is the valuable one. Any field the provider defaults but the emulator
does not return shows up as a permanent in-place update, and that is a real fidelity bug, not
a cosmetic one. It cuts both ways — a field the emulator returns that the configuration never
declared reads back as one Terraform has to remove. It has already caught these:

- `google_compute_network` omitting `networkFirewallPolicyEnforcementOrder`
- `google_pubsub_topic` echoing a `messageRetentionDuration` real Pub/Sub leaves unset
- `google_container_cluster` returning too thin a resource — the provider's cluster Read
  dereferences the config blocks without nil checks and **panicked the provider process**,
  twice: first on the top-level config blocks, then on `autoprovisioningNodePoolDefaults`
- `container_custom_endpoint` being generated with a version segment the provider appends
  itself, producing `/v1/v1/projects/...`
- `sql_custom_endpoint` the other way round: the provider's **handwritten** Cloud SQL client
  appends `sql/v1beta4/` itself while its **generated** one appends only `projects/...`, so
  the same endpoint arrives in two shapes — `/sql/v1beta4/sql/v1beta4/...` and
  `/sql/projects/...`. `ServiceDescriptor.to_native` now normalises both.
- `google_compute_router_nat` omitting `type`, which the provider defaults to `PUBLIC` and
  read as a change **forcing replacement on every plan**
- `google_compute_region_security_policy` returning a `region` self-link where the provider
  compares the bare name, and a `type` the configuration never set — again forcing replacement
- `google_artifact_registry_repository` and `google_compute_region_backend_service` echoing a
  `dockerConfig` / `localityLbPolicy` nobody asked for
- `google_sql_database_instance` returning an empty `maintenance_window`
- Artifact Registry reading only `repositoryId` when the provider sends `repository_id`

`provider.tf` also declares `var.minis3ns_endpoint`, which `main.tf` references — so running
the fixture without generating it fails immediately rather than applying against real Google
Cloud with whatever application-default credentials happen to be present.

## Deliberately absent

Two resources are left out because the provider, not the emulator, cannot reach a custom
endpoint for them — see "Known Terraform limitations" in the root README:
`google_dns_record_set` (its DNS client rewrites the base path into an unparseable URL) and
anything under Service Directory (google-beta only).
