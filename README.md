# minigcd

Local emulator for the GCP managed services available on **[S3NS Cloud de Confiance](https://www.s3ns.io/)**
— the Thales × Google sovereign cloud qualified SecNumCloud 3.2.

One Python process, one port, and the subset of Google Cloud APIs that S3NS actually
exposes — **plus guardrails that reject what S3NS rejects**.

Inspired by [ministack](https://github.com/ministackorg/ministack) (the AWS emulator), adapted
to a universe that dispatches on hostname instead of a signed credential scope.

## The name

*minigcd* is a mini **Google Cloud Dedicated**: Google Cloud run in its own universe by a
sovereign partner, with its own API domain, region and product catalog. Cloud de Confiance,
which S3NS operates, is such a universe, and it is the one this emulator reproduces today —
hence its domains (`s3nsapis.fr`), project prefix (`s3ns:`) and restrictions throughout. The
project used to be called *minis3ns*; the new name does not tie it to one operator.

Coming from *minis3ns* — a clean break, nothing reads the old names any more:

- the package, the command and the image are `minigcd`: `pip uninstall minis3ns` before
  `pip install .`, or the old `minis3ns` command stays on `PATH`, broken;
- the environment variables are `MINIGCD_*`, the control plane `/_minigcd/*`, the default
  state directory `.minigcd` (the compose volume `minigcd-state`), and the default demo
  project `s3ns:minigcd-demo`; old state is not migrated;
- the generated Terraform variable is `minigcd_endpoint`, so code referring to
  `var.minis3ns_endpoint` has to follow;
- guardrail errors carry `@type` `type.googleapis.com/minigcd.ParityViolation` and domain
  `minigcd.parity`, and emulator tokens start with `minigcd.`;
- transparent mode makes a new local CA: run `minigcd ca` and trust it, remove the old
  "minis3ns local CA" from the system trust store, delete the old `.minis3ns/` directory (it
  holds that CA's private key), and drop the old `# minis3ns` block from `/etc/hosts` before
  appending `minigcd dns`;
- `s3nslocal` keeps its name.

## Why not just a GCP emulator

Cloud de Confiance runs Google's code in a **separate universe**, and the differences are the
part that breaks deployments:

| | Google Cloud | Cloud de Confiance |
|---|---|---|
| API domain | `storage.googleapis.com` | `storage.s3nsapis.fr` |
| Universe domain | `googleapis.com` | `s3nsapis.fr` |
| Regions | dozens | **`u-france-east1` only**, zones `-a/-b/-c` |
| Project ids | `demo-project` | `s3ns:demo-project` |
| SA emails | `…@p.iam.gserviceaccount.com` | `…@p.s3ns.iam.gserviceaccount.com` |
| Identity | Cloud Identity | Workforce / Workload Identity Federation only |
| Catalog | ~200 products | ~45 products |

Code that works against `googleapis.com` can still fail on S3NS — a multi-region bucket, a
project id without the prefix, an API that Cloud de Confiance does not offer. minigcd fails
those **locally, at development time**, with an error naming the restriction:

```console
$ curl -X POST 'localhost:4599/storage/v1/b?project=s3ns:demo-project' -d '{"name":"eu-bucket","location":"EU"}'
{
  "error": {
    "code": 400,
    "status": "FAILED_PRECONDITION",
    "message": "Location 'EU' is a Google Cloud multi-region. Cloud de Confiance has no
                inter-region redundancy; use 'u-france-east1'.",
    "details": [{"rule": "single-region", "documentation": "https://documentation.s3ns.fr/..."}]
  }
}
```

The guardrails cover the S3NS restrictions that bite in practice:

| Rule | What it catches |
|---|---|
| `single-region` | multi-region / dual-region locations, and any region that is not `u-france-east1` |
| `project-prefix` | project ids missing the `s3ns:` universe prefix |
| `catalog` | products Cloud de Confiance does not offer at all |
| `service-usage` | calling an API the project has not enabled — the classic missing `gcloud services enable` |
| `machine-type` | anything outside C4, C3, M3, the Edge A3 type and the four A3 High types; names the S3NS equivalent |
| `disk-type` | any disk that is not Hyperdisk Balanced — no `pd-*` at all |
| `accelerator` | GPUs other than H100, and H100 on anything but the A3 Edge and A3 High types; TPUs |
| `architecture` | Arm machine types and Arm image families |
| `cost-optimization` | preemptible VMs — Spot VMs, their successor, are available |
| `confidential` | Confidential VMs (Shielded VM is available and is the supported option) |
| `default-network` | referring to a network that was never created — S3NS creates no `default` |
| `cluster-mode` | GKE Standard clusters; Autopilot only |
| `vpc-native` | route-based GKE clusters; VPC-native only |
| `release-channel` | the GKE Rapid channel; only Stable and Regular exist |
| `load-balancer-scope` | global backend services, URL maps, target proxies and forwarding rules — only regional load balancers exist |
| `network-tier` | Standard Tier; only Premium is offered |
| `backend-type` | backend buckets and Cloud CDN |
| `certificate-manager` | Google-managed SSL certificates; self-managed only |
| `armor-tier` | Cloud Armor Enterprise: Adaptive Protection, bot-management rules, reCAPTCHA actions, edge and network-edge policies |
| `ngfw-tier` | Cloud NGFW Enterprise: TLS inspection and security profile groups |
| `interconnect-type` | Cross-Cloud Interconnect; Dedicated and Partner only |
| `kms-protection-level` | Cloud HSM and EKM — `SOFTWARE` is the only protection level, so `generateRandomBytes` is refused too |
| `sql-engine` | Cloud SQL for SQL Server |
| `sql-edition` | Cloud SQL Enterprise edition; Enterprise Plus only |
| `sql-tier` | any tier outside the performance-optimized C3 shapes |
| `sql-storage` | `PD_SSD` and `PD_HDD`; Hyperdisk Balanced only |
| `sql-data-cache` | the Cloud SQL data cache |
| `sql-iam-auth` | IAM database authentication for users and groups; service accounts only |
| `sql-networking` | Cloud SQL private services access, PSC service automation, and PSC alongside a public IP; Private Service Connect only |
| `artifact-format` | Artifact Registry formats other than Docker, NPM, Apt and Yum |
| `artifact-mode` | remote and virtual Apt or Yum repositories; only Docker and NPM have them |
| `artifact-cleanup` | Artifact Registry cleanup policies |
| `federation-posix-username` | a workforce pool provider that does not map `google.posix_username` — optional on Google Cloud, required here or SSH breaks |
| `dns-visibility` | public DNS zones; private only |
| `vpc-sc-access-level` | standalone and custom access levels |
| `vpc-sc-bridge` | service perimeter bridges — use ingress/egress rules |
| `vpc-sc-service` | restricting an API outside the twenty VPC-SC supports (Service Usage is not one of them) |
| `vpc-sc-rule` | naming a service method, service account, identity group or VPC network in a perimeter rule |
| `run-accelerator` | GPUs on a Cloud Run service or job |
| `run-execution-environment` | the first-generation Cloud Run execution environment |
| `run-vpc-egress` | Serverless VPC Access connectors; Direct VPC egress only |
| `run-iap` | Identity-Aware Proxy on a Cloud Run service |
| `run-binary-authorization` | Binary Authorization on a Cloud Run service or job |
| `run-service-name` | Cloud Run service names over 50 characters — URLs are deterministic `*.s3nsrun.fr` only |
| `secret-replication` | user-managed Secret Manager replication; automatic, or a regional secret |
| `filestore-tier` | every Filestore tier but `REGIONAL` |
| `filestore-capacity` | a Filestore share outside 1 TiB – 9.75 TiB |
| `filestore-networking` | Filestore private services access and PSC; direct peering only |
| `composer-version` | Managed Airflow images other than Composer 3 |
| `composer-size` | Managed Airflow sizes other than Large |
| `composer-resilience` | Managed Airflow resilience modes other than high resilience |
| `transfer-source` | Storage Transfer from Azure Blob Storage, URL lists or agentless Amazon S3 |
| `transfer-event-driven` | event-driven Storage Transfer jobs |
| `contacts-category` | the `TECHNICAL_INCIDENTS` Essential Contacts category |

The Service Usage gate applies to projects you create **explicitly** (Terraform, `gcloud`,
Resource Manager), which is where that failure actually bites. Projects the emulator
auto-creates because a request happened to name one get every API enabled — you never asked
for that project, so being made to bootstrap it would be friction with no fidelity gain.

Set `MINIGCD_PARITY=warn` (or `off`) if you want a permissive GCP emulator instead.

## Install and run

minigcd is not published on PyPI — build it from this repository into a local virtual
environment:

```bash
git clone https://github.com/ricofehr/minigcd.git && cd minigcd
python3 -m venv .venv && source .venv/bin/activate
pip install .                  # add ".[grpc]" google-cloud-pubsub for the Pub/Sub gRPC listener
minigcd serve                  # http://127.0.0.1:4599, Pub/Sub gRPC on :4600
```

The `pip install` step builds the wheel from `pyproject.toml` (hatchling) and puts the
`minigcd` and `s3nslocal` entry points on the venv's `PATH`. Use `pip install -e .` if you
intend to edit the source.

```bash
docker compose up -d
curl localhost:4599/_minigcd/health
```

```bash
minigcd doctor                # check the setup
minigcd catalog               # what S3NS offers, and what is emulated
```

A VM, the S3NS way — note that the network has to exist first, and that only C4, C3, M3 and
the A3 machine types are accepted:

```bash
P=s3ns:demo-project; B=localhost:4599/compute/v1/projects/$P

curl -X POST $B/global/networks -d '{"name":"vpc-main"}'
curl -X POST $B/regions/u-france-east1/subnetworks \
     -d '{"name":"sub-main","network":"vpc-main","ipCidrRange":"10.10.0.0/24"}'
curl -X POST $B/zones/u-france-east1-a/instances -d '{
  "name":"vm-1","machineType":"c3-standard-4",
  "disks":[{"boot":true,"initializeParams":{"diskSizeGb":50}}],
  "networkInterfaces":[{"network":"vpc-main","subnetwork":"sub-main"}]}'

# refused: e2-medium does not exist in Cloud de Confiance
curl -X POST $B/zones/u-france-east1-a/instances \
     -d '{"name":"vm-2","machineType":"e2-medium","networkInterfaces":[{"network":"vpc-main"}]}'
```

## Emulated services

| Product | Endpoint | Notes |
|---|---|---|
| Resource Manager v3 | `cloudresourcemanager` | projects, folders, IAM policy, `s3ns:` prefix enforced |
| IAM v1 + SA Credentials | `iam`, `iamcredentials` | service accounts, keys, custom roles, **workforce and workload identity federation pools and providers**, token minting |
| Security Token Service | `sts` | workforce / workload federation exchange, with the audience resolved against a real pool |
| Service Usage v1 | `serviceusage` | enable/disable APIs — and the gate other calls check |
| API Keys v2 | `apikeys` | key CRUD and `keyString` |
| Access Context Manager v1 | `accesscontextmanager` | VPC-SC: access policies, access levels, service perimeters |
| Organization Policy v2 | `orgpolicy` | policies, constraints, custom constraints, `getEffectivePolicy` |
| Access Transparency v1 | `accessapproval` | settings and the approval-request lifecycle |
| API Discovery Service | `discovery` | directory and per-API documents, generated from the live route table |
| Cloud Storage v1 | `storage` | buckets, objects, media + multipart + resumable upload, prefix/delimiter listing, IAM |
| Pub/Sub v1 | `pubsub` | **REST and gRPC**, publish, pull/ack/nack with redelivery, push delivery |
| BigQuery v2 | `bigquery` | datasets, tables, `insertAll`, jobs — queries run on **DuckDB**, so results are real |
| BigQuery Reservation v1 | `bigqueryreservation` | commitments, reservations, assignments — slot arithmetic enforced |
| Lakehouse (BigLake) v1 | `biglake` | Iceberg catalogs, databases, tables |
| Cloud Logging v2 | `logging` | `entries.write`/`list`, log names, sinks |
| Cloud Monitoring v3 | `monitoring` | time series, metric and monitored-resource descriptors |
| Compute Engine v1 | `compute` | instances, Hyperdisk, snapshots, images, VPC, firewalls, routes, addresses, templates, MIGs, **load balancing, Cloud Armor, Cloud NGFW, Cloud Router/NAT/VPN/Interconnect**, operations |
| GKE v1 | `container` | Autopilot clusters, operations, server config |
| Cloud SQL v1beta4 | `sqladmin` | instances, databases, users, backup runs, operations, tiers, flags |
| Artifact Registry v1 | `artifactregistry` | repositories, packages, versions, tags, docker images, IAM |
| Cloud KMS v1 | `cloudkms` | key rings, keys, versions — **encrypt/decrypt and sign are real cryptography** |
| Cloud DNS v1 | `dns` | private managed zones, record sets, changes, server and response policies |
| Service Directory v1 | `servicedirectory` | namespaces, services, endpoints, `resolve`, IAM |
| Cloud Run v2 | `run` | services, jobs, `jobs:run` executions, IAM, deterministic `s3nsrun.fr` URLs |
| Secret Manager v1 | `secretmanager` | global and regional secrets, versions with `:access`, IAM |
| Filestore v1 | `file` | regional instances, operations |
| Managed Airflow v1 | `composer` | Composer 3 environments, operations |
| Storage Transfer v1 | `storagetransfer` | transfer jobs, agent pools |
| Essential Contacts v1 | `essentialcontacts` | contacts on projects, folders and organizations |
| Cloud Quotas v1 | `cloudquotas` | quota preferences, granted as asked |

### Catalogued, not yet emulated

These three are in the S3NS catalog, so enabling one through Service Usage succeeds and the
`catalog` rule does not call them unavailable. Calls to them answer **501 `UNIMPLEMENTED`**,
and `minigcd tf-provider` / `gcloud-config` generate no endpoint for them. S3NS offers no
Terraform for Bigtable, and has published no differences page for the other two.

| Product | Endpoint |
|---|---|
| Bigtable | `bigtableadmin` |
| Gemini Enterprise Agent Platform | `aiplatform` |
| Managed Service for Apache Spark | `dataproc` |

Essential Contacts is not on the S3NS products page, but it is one of the twenty services a
VPC Service Controls perimeter can restrict, so it has an endpoint too.

📖 **[`documentation/`](documentation/README.md) has a page per service** — what it is, what
Cloud de Confiance changes about it, what minigcd actually implements and where it stops, and
a Terraform example verified against a live emulator.

Several catalogued products share one endpoint, because that is how Google's APIs are
organised — Cloud Armor and Cloud NAT are Compute Engine resources, not services of their own,
and Terraform's `google_compute_security_policy` and `google_compute_router_nat` send traffic
to `compute/v1`. `minigcd catalog` lists them under the API that serves them:

| Catalogued product | Served by |
|---|---|
| Hyperdisk, Cloud GPUs, Shielded VM, Container-Optimized OS | `compute` |
| Virtual Private Cloud, Cloud Load Balancing, Google Cloud Armor, Cloud NGFW | `compute` |
| Cloud NAT, Cloud Router, Cloud VPN, Cloud Interconnect, Network Service Tiers, Private Service Connect | `compute` |
| VPC Service Controls | `accesscontextmanager` |
| Cloud Audit Logs | `logging` |
| Workforce / Workload Identity Federation | `sts` |
| Cloud Code (IntelliJ, VS Code) | *no API — IDE plugins* |

### What is control plane and what is real

Most of the emulator is **control-plane only**. A VM gets a real status lifecycle
(`RUNNING` → `TERMINATED` → `RUNNING`), an IP allocated from its subnet, an ephemeral external
IP when an access config asks for one, and a boot disk materialised as a genuine `disks`
resource so `disks.list` agrees with the instance — but **nothing boots**, and a startup
script never runs. Likewise a GKE cluster gets an endpoint and a CA certificate but has no
Kubernetes API behind it, so **`kubectl` will not talk to it**. This is the same trade-off
LocalStack makes for EC2: what a local dev loop needs is the control plane.

The same boundary applies to the newer services:

| | Real | Not real |
|---|---|---|
| **BigQuery** | queries run on DuckDB, so results are correct | — |
| **Cloud KMS** | AES-GCM encrypt/decrypt and RSA/EC signing; a signature verifies against the PEM from `getPublicKey` | key material is emulated, not protected |
| **Cloud SQL** | instance, database and user metadata, connection name, IP, CA certificate | **no MySQL or PostgreSQL listens** — run one in Docker |
| **Artifact Registry** | repositories, packages, versions, tags, IAM, registry URIs | **`docker push` will not work** — the Registry v2 blob protocol is out of scope |
| **Cloud DNS** | zones, record sets and the transactional changes API | nothing resolves DNS |
| **Cloud VPN / Interconnect** | tunnels report `ESTABLISHED`, attachments get link-local addresses | no packets move |
| **Secret Manager** | versions store their payload, and `:access` returns it | nothing expires or rotates |
| **Cloud Run, Filestore, Managed Airflow** | resources, URLs, operations; `jobs:run` records an execution | **no container, NFS server or Airflow runs** |
| **Storage Transfer, Cloud Quotas** | jobs, agent pools, quota preferences | no data is copied; every quota is granted as asked |

Cloud KMS destroys its key material on `POST /_minigcd/reset`, like everything else. It is
emulated key material in a development tool — see [Security](#security).

## Connecting clients

Two modes. The default needs no root, no certificates and no DNS changes.

### Endpoint override (default)

Every service is reachable at `http://localhost:4599/<service>/<version>/…`. A dozen S3NS APIs
share a bare `/v1/projects` path, so the synthetic `/<service>` root is what disambiguates them
on a single port.

**Terraform**

```bash
minigcd tf-provider > provider_override.tf
terraform init && terraform apply
```

```hcl
provider "google" {
  project                 = "s3ns:demo-project"
  region                  = "u-france-east1"
  universe_domain         = "s3nsapis.fr"
  access_token            = "minigcd-local"
  storage_custom_endpoint = "http://localhost:4599/storage/v1/"
  pubsub_custom_endpoint  = "http://localhost:4599/pubsub/v1/"
  # …one per emulated service
}
```

**gcloud**

```bash
minigcd gcloud-config | bash          # writes into your active gcloud configuration
s3nslocal gcloud storage buckets list --project s3ns:demo-project   # or leave it untouched
```

**Python**

```python
from google.api_core.client_options import ClientOptions
from google.auth.credentials import AnonymousCredentials
from google.cloud import storage

credentials = AnonymousCredentials()
credentials._universe_domain = "s3nsapis.fr"   # must match the client, see the gotcha below

client = storage.Client(
    project="s3ns:demo-project",
    credentials=credentials,
    client_options=ClientOptions(
        api_endpoint="http://localhost:4599", universe_domain="s3nsapis.fr"
    ),
)
bucket = client.create_bucket("my-bucket", location="u-france-east1")
bucket.blob("hello.txt").upload_from_string("bonjour")
```

Pub/Sub uses gRPC and honours the standard variable:

```bash
export PUBSUB_EMULATOR_HOST=localhost:4600
```

`minigcd env` prints every variable the client libraries read directly.

> **Gotcha.** Google SDKs compare `credentials.universe_domain` against the client's configured
> `universe_domain` and abort on mismatch — this is the single most common reason a naive
> endpoint override fails against a sovereign cloud. Set both, or use a credentials file from
> `minigcd seed`, which carries `"universe_domain": "s3nsapis.fr"`.

### Transparent mode

Serves `https://*.s3nsapis.fr` from localhost so **unmodified** application code runs untouched
— the same bytes on the wire against the emulator and against real S3NS.

```bash
minigcd ca                              # generate the local CA, prints how to trust it
minigcd dns | sudo tee -a /etc/hosts    # map *.s3nsapis.fr to 127.0.0.1
sudo minigcd serve --transparent        # :443, host-based routing
```

Only `GOOGLE_CLOUD_UNIVERSE_DOMAIN=s3nsapis.fr` is then needed. `oauth2.s3nsapis.fr` and
`sts.s3nsapis.fr` are emulated too, so service-account-key and federation flows complete.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `MINIGCD_HOST` | `127.0.0.1` | bind address |
| `MINIGCD_PORT` | `4599` | HTTP port |
| `MINIGCD_GRPC_PORT` | `4600` | Pub/Sub gRPC port |
| `MINIGCD_PARITY` | `strict` | `strict` \| `warn` \| `off` — how S3NS restrictions are treated |
| `MINIGCD_PERSIST` | unset | keep state across restarts |
| `MINIGCD_STATE_DIR` | `.minigcd` | state, objects, DuckDB file and certificates |
| `MINIGCD_TRANSPARENT` | unset | serve `https://*.s3nsapis.fr` on `:443` |
| `MINIGCD_LOG_LEVEL` | `info` | log verbosity |

## Control plane

| Endpoint | Purpose |
|---|---|
| `GET /_minigcd/health` | version, universe, parity mode, emulated services |
| `POST /_minigcd/reset` | wipe all state — call it between tests |
| `GET /_minigcd/catalog` | the S3NS product catalog with availability |
| `GET /_minigcd/routes` | every registered route template |
| `POST /_minigcd/seed` | create a project, a service account and usable credentials |

## Architecture

Clean Architecture, dependencies point inward only:

```
minigcd/
  domain/           universe, catalog, IAM policy, errors, names — no framework imports
  application/      use cases, ports, S3NS parity rules
  infrastructure/   ASGI gateway, routing, gRPC, persistence, object store, DuckDB, TLS
  interfaces/       minigcd CLI, s3nslocal, config generators
```

`domain/catalog.py` is the single source of truth: routing, Service Usage, the `catalog`
command and the Terraform/gcloud generators are all derived from it, so adding a service is a
descriptor plus a use-case module.

Requests are dispatched by **`Host` header** first (transparent mode), then by **URL path**
(override mode) — unlike an AWS emulator, there is no signed credential scope to read.

## Examples

[`examples/`](examples/README.md) holds two complete three-tier applications, written as
Terraform modules and applied against a local emulator by one script:

```bash
./examples/run.sh            # small: one C3 VM, an HTTP load balancer, one Cloud SQL — 31 resources
./examples/run.sh large      # 3-VM scale set, HTTPS + Cloud Armor, Cloud SQL with a read
                             # replica, GKE Autopilot, Pub/Sub between them — 61 resources
```

Both are hardened rather than minimal — no public addresses on any workload, deny-by-default
firewalls in both directions, one least-privilege service account per tier, customer-managed
keys, IAM database authentication with no stored password — and both end with
`plan -detailed-exitcode`, so a deployment that would drift fails the run.

`examples/README.md` maps every choice in them onto the S3NS restriction that forced it.

## Development

```bash
pip install -e ".[dev,grpc,conformance]"
pytest                      # unit, parity and conformance
black . && isort . && flake8 .
git ls-files -z '*.sh' '*.bash' .claude/scripts/base-ref | xargs -0 -r shellcheck
tofu fmt -check -recursive && tflint --recursive
```

Two suites do the real work.

**Conformance** drives a live emulator through the stock `google-cloud-storage`,
`google-cloud-pubsub`, `google-cloud-bigquery`, `google-cloud-compute`,
`google-cloud-container` and `google-cloud-kms` clients — the only way to know the wire
format, and the universe-domain handling, is right. It is what caught the emulator reading
enums as names when the generated clients ask for `$alt=json;enum-encoding=int` and send
`1` instead of `"ENCRYPT_DECRYPT"`; the KMS test also round-trips real ciphertext, so a
wire-format mistake fails a decrypt rather than returning something plausible.

**The IaC fixture** (`tests/tofu/`) provisions nineteen resources with real OpenTofu — VPC,
subnetwork, firewall, C3 instance, GKE Autopilot cluster, bucket, topic, dataset, KMS key,
private DNS zone, Artifact Registry repository, Cloud SQL instance and database, regional
health check, backend service and Cloud Armor policy, and a Cloud Router with Cloud NAT —
then asserts `tofu plan` is empty:

```bash
minigcd serve &
cd tests/tofu && minigcd tf-provider --project s3ns:demo-project > provider.tf
tofu init && tofu apply -auto-approve
tofu plan -detailed-exitcode      # must exit 0
tofu destroy -auto-approve
```

The no-drift assertion is the sharp one, and it cuts both ways: a field the provider defaults
but the emulator does not return becomes a permanent in-place update, and a field the emulator
returns that the configuration never declared becomes a permanent removal. See
`tests/tofu/README.md` for the bugs it has already caught — including two that panicked the
provider process outright.

### Known Terraform limitations

A handful of resources cannot be driven against **any** endpoint override, for reasons in the
provider rather than the emulator. Every one of those APIs is fully emulated; use `gcloud`, a
client library or `curl` for them, and see the service page in
[`documentation/`](documentation/README.md) for a worked example.

- **`google_service_account`, `google_project_iam_custom_role`.** These are handwritten
  resources on the provider's shared IAM client, which rebuilds its base path from the universe
  domain and discards `iam_custom_endpoint`. Requests go to the **real** `iam.s3nsapis.fr` —
  which resolves publicly — so they leave your machine rather than failing. Nothing sensitive
  goes with them (the generated provider sets `access_token = "minigcd-local"`), but **an
  endpoint override does not contain all of your traffic.** IAM *bindings* on other services
  are generated resources and work normally.
- **`google_dns_record_set`.** The provider builds its DNS client with
  `strings.ReplaceAll(RemoveBasePathVersion(base), "/dns/", "")`
  ([`google/services/dns/client.go`](https://github.com/hashicorp/terraform-provider-google/blob/main/google/services/dns/client.go)),
  which assumes the production URL shape and turns `http://localhost:4599/dns/v1/` into the
  unparseable `http://localhost:4599v1/`. `google_dns_managed_zone` uses the generated client
  and is fine.
- **`google_project`.** Create and read both succeed, then the provider stalls inside its own
  project-creation state machine waiting on billing and quota services Cloud de Confiance does
  not expose. Create the project with `gcloud` or the API — which is how it works on real S3NS
  anyway — and let Terraform manage what is inside it. The `v1` and `v3` project lifecycles are
  both emulated.
- **Service Directory.** Its resources exist only in the `google-beta` provider, which has no
  `service_directory_custom_endpoint` in the GA one — so `minigcd tf-provider` does not emit
  that argument.

Two more, which shape a configuration rather than blocking one:

- **Cloud Armor on a regional load balancer needs provider 7.x or later.** `security_policy` on
  `google_compute_region_backend_service` does not exist in 6.x, and the global backend
  service that does have it is refused by the `load-balancer-scope` rule. Both `tests/tofu/` and
  [`examples/`](examples/README.md) pin `~> 8.0`.
- **No autoscaler.** `google_compute_autoscaler` has no collection to talk to — a managed
  instance group runs at a fixed size.

### Agent tooling

The repository is set up for agent-driven, spec-driven development with
[OpenSpec](https://github.com/Fission-AI/OpenSpec). It works the same in Claude Code, opencode and
Antigravity (`agy`), with no configuration needed in your home directory:

| Path | Contents |
|---|---|
| `CLAUDE.md`, `AGENTS.md` | Rules for every coding agent (workflow, dev rules, style, no personal data). |
| `.agents/` | Skills shared by every harness (`new-task`, `post-impl-check`, `push-pr`, `openspec-*`), and the agents and rules for `agy`. |
| `.claude/` | Claude Code agents, settings, helper scripts, and links to the shared skills. |
| `.opencode/` | The agents for opencode. |
| `openspec/` | Specs and in-flight changes. |
| `.github/workflows/` | `ci` (its `lint` job lints Python, shell and Terraform and tests the release script), `openspec-archive` (archives merged changes), `release` and `release-notes` (see Releases). |
| `.github/dependabot.yml` | Weekly updates for GitHub Actions, pip, the pinned OpenSpec CLI (npm) and the Docker base image. |

Start a task with `/new-task <what you want>` (Claude Code) or by asking the agent to run the
`new-task` skill. Prerequisites: `git`, `gh` (authenticated), and the `openspec` CLI 2.x (the committed skills
use its project scope).

## Releases

Every merged `feat` (minor), `fix` (patch) or `<type>!` PR is tagged `vX.Y.Z` and released by
`.github/workflows/release.yml`, with the bullets the PR adds to `CHANGELOG/unreleased.md` as
its notes (the `release-notes` check fails such a PR without one). A follow-up `chore(release)`
PR then moves those notes into `CHANGELOG/CHANGELOG-X.Y.md`. The PR title's conventional type
picks the bump; any other type (`chore`, `ci`, `docs`, `test`, …) releases nothing. The history
was backfilled from `v0.1.0`. The project is pre-1.0: the major stays 0, so avoid `!` titles
until it is declared stable.

## Security

minigcd is a **development tool, not a security boundary**. It mints structurally valid but
unverifiable tokens, accepts any credential, and never checks authorization:
`testIamPermissions` answers yes to everything so Terraform plans stay clean.

**Do not expose it beyond localhost.** It binds `127.0.0.1` by default; the Docker image binds
`0.0.0.0` so the container is reachable, which is safe only on a private Docker network. Anyone
who can reach the port can read and write every emulated resource.

Hardening that is in place regardless, because these would be dangerous even locally:

- **BigQuery SQL is sandboxed.** DuckDB runs with `enable_external_access=False`, so a query
  cannot `read_text('/etc/passwd')`, `COPY … TO` a file, or `INSTALL httpfs` and make outbound
  requests. Dataset and table ids are validated and identifier-quoted, so they cannot break out
  of the generated DDL.
- **The local CA is name-constrained** to `.s3nsapis.fr` and `localhost`, so the certificate you
  are asked to trust system-wide cannot sign for anything else. Its key is created `0600`.
- **Query results are capped** at 100 000 rows, and `maxResults` is honoured.
- **Private material is never echoed back.** An SSL certificate's `privateKey` and a VPN
  tunnel's `sharedSecret` are accepted and dropped, as the real APIs do — otherwise they
  would appear in every `list` response.

**Cloud KMS is not a key management service.** The cryptography is real — AES-GCM, RSA, EC —
but the keys are not protected: symmetric key material is derived deterministically from the
key version's resource name, so anyone who knows the name can decrypt, and asymmetric private
keys sit in the state store in plaintext. That is deliberate, so a persisted emulator can
still decrypt what it encrypted before a restart. **Never encrypt anything real with it**, and
never copy a ciphertext it produced into somewhere that matters.

**Secret Manager is not a secret store either.** Secret versions keep their payload in the
state store, in plaintext — with `--persist`, in `state.json`, which is written owner-only
(`0600`) but not encrypted. Feed it placeholders, never a real credential.

Pub/Sub **push subscriptions post to whatever `pushEndpoint` you configure**, with no
domain-ownership check — that is inherent to emulating push locally, but it means a push
subscription can reach any host the emulator can reach. Keep that in mind on a shared network.

## License

MIT. See [LICENSE](LICENSE).

## References

- [S3NS product catalog](https://documentation.s3ns.fr/products)
- [Key differences from Google Cloud](https://documentation.s3ns.fr/docs/overview/tpc-key-differences)
- [Regions and zones](https://documentation.s3ns.fr/docs/get-started-tpc/regions-and-zones)
- [Set up the gcloud CLI for Cloud de Confiance](https://documentation.s3ns.fr/docs/get-started-tpc/setup-gcloud)
