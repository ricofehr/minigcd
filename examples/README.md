# Examples

Two complete three-tier applications, written the way you would actually deploy on
**S3NS Cloud de Confiance**, and applied against a local minis3ns.

```bash
./run.sh                 # small, the default
./run.sh large
./run.sh small --plan-only
./run.sh large --destroy
```

`run.sh` starts the emulator if nothing is already listening, generates the provider
configuration, creates the project and service accounts Terraform cannot create itself, and
applies. Then it runs `plan -detailed-exitcode` and **fails if anything drifts** — a clean
apply only proves the API accepted the request; an empty plan proves it answered with what the
provider expected to read back.

Everything works with `tofu` or `terraform`, and needs no cloud credentials of any kind.

## The two form factors

| | small | large |
|---|---|---|
| Application tier | one C3 VM in an unmanaged instance group | instance template + managed instance group, **3 × c3-standard-8** |
| Exposure | regional external ALB, **HTTP** | regional external ALB, **HTTPS** with a self-managed certificate |
| Edge security | firewall rules only | **Cloud Armor**: IP deny list, per-client rate limiting with ban |
| Database | Cloud SQL PostgreSQL 16, zonal, Private Service Connect | **REGIONAL** primary + **read replica**, 30 retained backups, PITR |
| Containers | — | **GKE Autopilot**, private nodes, CMEK on etcd |
| Messaging | — | **Pub/Sub** VM → GKE, dead-letter topic, CMEK, split publisher/subscriber IAM |
| Keys and artifacts | — | Cloud KMS key with rotation, Artifact Registry Docker repository |
| Resources applied | 31 | 61 |

```
small                                   large
─────                                   ─────
internet                                internet
   │                                       │
   ▼                                       ▼
regional ALB (HTTP)                     regional ALB (HTTPS) ── Cloud Armor
   │                                       │
   ▼                                       ▼
instance group ── 1 × C3 VM             MIG ── 3 × C3 VM ──▶ Pub/Sub ──▶ GKE Autopilot
   │                                       │
   ▼                                       ▼
Cloud SQL (PSC, no public IP)           Cloud SQL primary ──▶ read replica
```

## Layout

Each form factor is self-contained, so either one can be copied out whole.

```
examples/
  run.sh                       form factor, emulator lifecycle, apply, no-drift assertion
  lib/bootstrap.sh             project and service accounts — what Terraform cannot do here
  small/
    modules/{project,network,iam,compute,database,loadbalancer}/
    environments/dev/
  large/
    modules/{project,network,iam,security,compute,database,gke,messaging,loadbalancer}/
    environments/dev/
```

Modules take inputs and return outputs; the environment composes them and holds every
default. Nothing but `terraform.tfvars` needs editing to point either example at a different
project.

## What the S3NS guardrails forced

These are not stylistic choices. minis3ns refuses each alternative with the rule that names
the restriction, which is the point of developing against it rather than against a generic
GCP emulator.

| Choice in the examples | Why it could not be otherwise |
|---|---|
| `c3-standard-4` / `c3-standard-8` | C3, M3 and one Edge A3 machine type are the entire catalogue — no E2, no N2 (`machine-type`) |
| `hyperdisk-balanced` everywhere | the only block storage type; `pd-ssd` and `pd-balanced` do not exist (`disk-type`) |
| no Spot or preemptible instances | no cost-saving provisioning model is offered at all (`cost-optimization`) |
| Shielded VM, not Confidential VM | Confidential VM is not available; Shielded VM is the hardening option (`confidential`) |
| every VPC created explicitly | Cloud de Confiance creates no `default` network (`default-network`) |
| every load-balancer resource regional | there is no global load balancer — no global backend service, url map, target proxy or forwarding rule (`load-balancer-scope`) |
| Premium network tier | Standard Tier is not offered (`network-tier`) |
| instance-group backends, no backend buckets | backend buckets and Cloud CDN are both absent (`backend-type`) |
| self-managed TLS certificate | Google-managed certificates and Certificate Manager are not available (`certificate-manager`) |
| Cloud Armor rate limiting only | Adaptive Protection, bot-management rules and reCAPTCHA actions are Enterprise-tier (`armor-tier`) |
| PostgreSQL, `ENTERPRISE_PLUS`, `db-perf-optimized-C-*`, `HYPERDISK_BALANCED` | SQL Server, Enterprise edition, every other tier and `PD_SSD` are all refused (`sql-engine`, `sql-edition`, `sql-tier`, `sql-storage`) |
| `CLOUD_IAM_SERVICE_ACCOUNT` database users | IAM database authentication covers service accounts only (`sql-iam-auth`) |
| GKE Autopilot, `REGULAR` channel, VPC-native | Standard clusters, the Rapid channel and route-based clusters do not exist (`cluster-mode`, `release-channel`, `vpc-native`) |
| KMS `SOFTWARE` protection level | Cloud HSM and external key management are both absent (`kms-protection-level`) |
| Artifact Registry standard Docker repository | remote and virtual repositories, other formats, and cleanup policies are all refused (`artifact-mode`, `artifact-format`, `artifact-cleanup`) |
| `s3ns:`-prefixed project id, `u-france-east1` | the universe prefix and the single region (`project-prefix`, `single-region`) |
| Cloud SQL reached over **Private Service Connect**, not `private_network` | *private services access* — the VPC-peering model every Google Cloud tutorial uses for a private IP — does not exist in Cloud de Confiance, and neither does PSC with service automation (`sql-networking`) |

That last row is the one worth pausing on. Writing these examples is what found it: the first
draft of both used `private_network`, the emulator accepted it, and only the Cloud SQL
differences page said otherwise. The `sql-networking` rule now refuses it — so a configuration
copied from a Google Cloud tutorial fails here, at development time, with a message naming
Private Service Connect, instead of failing at deploy time against real Cloud de Confiance.

## The security posture, deliberately

Beyond what the guardrails force:

- **No workload has a public address.** No instance gets an `access_config`; Cloud SQL sets
  `ipv4_enabled = false` and publishes a Private Service Connect attachment instead; GKE nodes
  are private and the control plane's endpoint is private too. Only the load balancer's static
  address faces the internet. Outbound traffic leaves through Cloud NAT.
- **Firewall rules deny by default, in both directions.** A catch-all deny at priority 65534
  sits below narrow allows: health-check probers and the load balancer's proxy-only subnet
  inbound, TLS and PostgreSQL outbound. Egress default-deny is the half people skip — and in
  the large example it is scoped to the application tag rather than the whole VPC, because an
  untargeted egress deny also catches the Autopilot nodes, which carry GKE-managed tags this
  configuration cannot set. `large/modules/network/main.tf` says so at the rule.
- **Private Google Access** on the application subnet, so the `s3nsapis.fr` endpoints are
  reachable without an external IP.
- **VPC flow logs** on the application subnet at full sampling with all metadata.
- **One service account per tier, no basic roles.** The `iam` module's variable validation
  refuses `roles/owner`, `roles/editor` and `roles/viewer` outright. In the large example the
  VM tier can publish and reach Cloud SQL, the cluster tier can subscribe and decrypt, and
  neither can do the other's job. Pub/Sub bindings are on the topic and the subscription, not
  the project.
- **No database password anywhere.** The application authenticates to Cloud SQL as the service
  account its instances run as, over `ENCRYPTED_ONLY` TLS.
- **Shielded VM fully enabled** — secure boot, vTPM and integrity monitoring are all off by
  default and all three are turned on here.
- **OS Login on, project-wide SSH keys blocked, serial port off.** No rule opens port 22.
- **Customer-managed keys** on the Artifact Registry repository, the Pub/Sub topics and GKE's
  etcd, from a key ring with 90-day rotation — together with the `cryptoKeyEncrypterDecrypter`
  grants to each product's Google-managed service agent, without which naming the key fails at
  create. Cloud SQL and the boot disks are *not* CMEK'd here; both support it, and both would
  need their own service-agent grant.
- **Backups that mean something**: point-in-time recovery with transaction-log retention, not
  just a nightly snapshot.
- **The boot image is pinned.** A data source resolves the family to the image it currently
  points at, so the version in use is a value you can read, diff and roll back — rather than
  whatever the family meant on the day of the last apply.

## What is generated, and what you are looking at

`run.sh` writes two files into each environment directory. Both are gitignored.

- **`provider.tf`** — from `minis3ns tf-provider`. It hard-codes the emulator's host and port
  and declares `var.minis3ns_endpoint`. With the file missing, every reference to that variable
  is undeclared and Terraform stops before touching anything — which is the real protection
  against applying to Google Cloud with whatever application-default credentials happen to be
  present. The `check` block in `versions.tf` is a second, weaker net: a failed `check`
  assertion is a *warning*, so it will tell you the endpoint looks wrong but will not stop you.
- **`bootstrap.auto.tfvars`** — the project number and the service account emails
  `lib/bootstrap.sh` created.

## Working around the provider, not the emulator

Three things are done outside Terraform. All three are limitations of the Google provider
against **any** endpoint override, not of minis3ns, and all three are covered in "Known
Terraform limitations" in the [root README](../README.md).

- **The project** is created by `lib/bootstrap.sh`. `google_project`'s creation state machine
  waits on billing and quota services Cloud de Confiance does not expose, so it never
  completes. The `project` module still owns what belongs in Terraform: the Service Usage
  enablement every other resource depends on.
- **Service accounts** are created by `lib/bootstrap.sh` too. `google_service_account` is a
  handwritten resource on the provider's shared IAM client, which rebuilds its base path from
  the universe domain and discards `iam_custom_endpoint` — the request would leave your
  machine for the real `iam.s3nsapis.fr` instead of reaching the emulator. IAM *bindings* are
  generated resources and work normally, which is why the `iam` module is only bindings.
- **The provider is pinned to `~> 7.0`**, not the `~> 6.0` of `tests/tofu/`. The regional
  backend service only gained a `security_policy` argument in 7.x, and without it Cloud Armor
  cannot be attached to a regional load balancer from HCL at all.

Two more differences worth knowing about:

- **No autoscaler.** The large example's group runs at a fixed size: minis3ns has no
  `autoscalers` collection, and Cloud de Confiance sells no cost-saving provisioning model to
  scale into anyway.
- **Nothing boots.** The emulator is a control plane. The VMs have no operating system, the
  GKE cluster has no Kubernetes API behind it, and no PostgreSQL listens on the Cloud SQL
  address. What these examples exercise is every API call a real deployment makes, and every
  restriction Cloud de Confiance would apply to it.

## Re-running

minis3ns keeps state in memory unless `MINIS3NS_PERSIST` is set, so restarting it empties it.
`run.sh` notices — if the project is definitely gone, everything the example created is gone
with it, and it discards the local Terraform state rather than letting a refresh fail on
resources that no longer exist. Only a 404 counts as gone: an unreachable emulator leaves the
state alone and lets Terraform fail loudly instead.

**A run is ephemeral unless you own the emulator.** When `run.sh` starts minis3ns it also
stops it on the way out, so the deployment disappears with the process — and a later
`--destroy` finds nothing to destroy. Start the emulator yourself and every invocation reuses
it:

```bash
minis3ns serve &
./run.sh large              # 61 resources, no drift
./run.sh large --destroy    # 61 destroyed
```

Applying twice against the same emulator is the interesting case, and it is exactly what the
no-drift check covers.
