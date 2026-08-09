# OpenTofu / Terraform fixture

The end-to-end check that matters most: a real IaC tool provisioning against the emulator.

`main.tf` covers both phases — VPC, subnetwork, firewall, a C3 instance with a Hyperdisk boot
disk, a GKE Autopilot cluster, a bucket, a Pub/Sub topic and a BigQuery dataset.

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
a cosmetic one. It has already caught three:

- `google_compute_network` omitting `networkFirewallPolicyEnforcementOrder`
- `google_pubsub_topic` echoing a `messageRetentionDuration` real Pub/Sub leaves unset
- `google_container_cluster` returning too thin a resource — the provider's cluster Read
  dereferences the config blocks without nil checks and **panicked the provider process**,
  twice: first on the top-level config blocks, then on `autoprovisioningNodePoolDefaults`
- `container_custom_endpoint` being generated with a version segment the provider appends
  itself, producing `/v1/v1/projects/...`

`provider.tf` also declares `var.minis3ns_endpoint`, which `main.tf` references — so running
the fixture without generating it fails immediately rather than applying against real Google
Cloud with whatever application-default credentials happen to be present.
