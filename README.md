# minis3ns

Local emulator for the GCP managed services available on **[S3NS Cloud de Confiance](https://www.s3ns.io/)**
— the Thales × Google sovereign cloud qualified SecNumCloud 3.2.

One Python process, one port, and the subset of Google Cloud APIs that S3NS actually
exposes — **plus guardrails that reject what S3NS rejects**.

Inspired by [ministack](https://github.com/ministackorg/ministack) (the AWS emulator), adapted
to a universe that dispatches on hostname instead of a signed credential scope.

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
| Catalog | ~200 products | ~35 products |

Code that works against `googleapis.com` can still fail on S3NS — a multi-region bucket, a
project id without the prefix, an API that Cloud de Confiance does not offer. minis3ns fails
those **locally, at development time**, with an error naming the restriction:

```console
$ curl -X POST 'localhost:4599/storage/v1/b?project=s3ns:demo-project' -d '{"name":"x","location":"EU"}'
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
| `machine-type` | anything outside C3, M3 and the single Edge A3 type; names the S3NS equivalent |
| `disk-type` | any disk that is not Hyperdisk Balanced — no `pd-*` at all |
| `accelerator` | GPUs other than H100, and H100 on anything but `a3-edgegpu-8g-nolssd`; TPUs |
| `architecture` | Arm machine types and Arm image families |
| `cost-optimization` | Spot and preemptible VMs — "no cost-saving features are available" |
| `confidential` | Confidential VMs (Shielded VM is available and is the supported option) |
| `default-network` | referring to a network that was never created — S3NS creates no `default` |
| `cluster-mode` | GKE Standard clusters; Autopilot only |
| `vpc-native` | route-based GKE clusters; VPC-native only |
| `release-channel` | the GKE Rapid channel; only Stable and Regular exist |

The Service Usage gate applies to projects you create **explicitly** (Terraform, `gcloud`,
Resource Manager), which is where that failure actually bites. Projects the emulator
auto-creates because a request happened to name one get every API enabled — you never asked
for that project, so being made to bootstrap it would be friction with no fidelity gain.

Set `MINIS3NS_PARITY=warn` (or `off`) if you want a permissive GCP emulator instead.

## Install and run

```bash
pip install minis3ns
minis3ns serve                 # http://127.0.0.1:4599, Pub/Sub gRPC on :4600
```

```bash
docker compose up -d
curl localhost:4599/_minis3ns/health
```

```bash
minis3ns doctor                # check the setup
minis3ns catalog               # what S3NS offers, and what is emulated
```

A VM, the S3NS way — note that the network has to exist first, and that only C3, M3 and the
Edge A3 machine types are accepted:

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
| IAM v1 + SA Credentials | `iam`, `iamcredentials` | service accounts, keys, custom roles, token minting |
| Security Token Service | `sts` | workforce / workload federation exchange |
| Service Usage v1 | `serviceusage` | enable/disable APIs — and the gate other calls check |
| API Keys v2 | `apikeys` | key CRUD and `keyString` |
| Cloud Storage v1 | `storage` | buckets, objects, media + multipart + resumable upload, prefix/delimiter listing, IAM |
| Pub/Sub v1 | `pubsub` | **REST and gRPC**, publish, pull/ack/nack with redelivery, push delivery |
| BigQuery v2 | `bigquery` | datasets, tables, `insertAll`, jobs — queries run on **DuckDB**, so results are real |
| Cloud Logging v2 | `logging` | `entries.write`/`list`, log names, sinks |
| Cloud Monitoring v3 | `monitoring` | time series, metric and monitored-resource descriptors |
| Compute Engine v1 | `compute` | instances, Hyperdisk, snapshots, images, machine/disk/accelerator types, VPC networks, subnetworks, firewalls, routes, addresses, templates, MIGs, zonal/regional/global operations |
| GKE v1 | `container` | Autopilot clusters, operations, server config |

Compute Engine covers the whole S3NS **Calcul** category: Hyperdisk, Cloud GPUs, Shielded VM
and Container-Optimized OS are facets of that one API, not separate products.

In the catalog but not yet emulated (they answer `UNIMPLEMENTED`, never a confusing 404):
Cloud SQL, Artifact Registry, Cloud KMS, Cloud DNS, VPC-SC, Org Policy, Cloud NGFW,
Cloud Armor, Load Balancing, Service Directory, BigQuery Reservation, Access Context Manager,
Access Transparency.

### What Compute Engine does and does not do

Instances and clusters are **control-plane only**. A VM gets a real status lifecycle
(`RUNNING` → `TERMINATED` → `RUNNING`), an IP allocated from its subnet, an ephemeral external
IP when an access config asks for one, and a boot disk materialised as a genuine `disks`
resource so `disks.list` agrees with the instance — but **nothing boots**, and a startup
script never runs. Likewise a GKE cluster gets an endpoint and a CA certificate but has no
Kubernetes API behind it, so **`kubectl` will not talk to it**. This is the same trade-off
LocalStack makes for EC2: what a local dev loop needs is the control plane.

## Connecting clients

Two modes. The default needs no root, no certificates and no DNS changes.

### Endpoint override (default)

Every service is reachable at `http://localhost:4599/<service>/<version>/…`. A dozen S3NS APIs
share a bare `/v1/projects` path, so the synthetic `/<service>` root is what disambiguates them
on a single port.

**Terraform**

```bash
minis3ns tf-provider > provider_override.tf
terraform init && terraform apply
```

```hcl
provider "google" {
  project                 = "s3ns:demo-project"
  region                  = "u-france-east1"
  universe_domain         = "s3nsapis.fr"
  access_token            = "minis3ns-local"
  storage_custom_endpoint = "http://localhost:4599/storage/v1/"
  pubsub_custom_endpoint  = "http://localhost:4599/pubsub/v1/"
  # …one per emulated service
}
```

**gcloud**

```bash
minis3ns gcloud-config | bash          # writes into your active gcloud configuration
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

`minis3ns env` prints every variable the client libraries read directly.

> **Gotcha.** Google SDKs compare `credentials.universe_domain` against the client's configured
> `universe_domain` and abort on mismatch — this is the single most common reason a naive
> endpoint override fails against a sovereign cloud. Set both, or use a credentials file from
> `minis3ns seed`, which carries `"universe_domain": "s3nsapis.fr"`.

### Transparent mode

Serves `https://*.s3nsapis.fr` from localhost so **unmodified** application code runs untouched
— the same bytes on the wire against the emulator and against real S3NS.

```bash
minis3ns ca                              # generate the local CA, prints how to trust it
minis3ns dns | sudo tee -a /etc/hosts    # map *.s3nsapis.fr to 127.0.0.1
sudo minis3ns serve --transparent        # :443, host-based routing
```

Only `GOOGLE_CLOUD_UNIVERSE_DOMAIN=s3nsapis.fr` is then needed. `oauth2.s3nsapis.fr` and
`sts.s3nsapis.fr` are emulated too, so service-account-key and federation flows complete.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `MINIS3NS_HOST` | `127.0.0.1` | bind address |
| `MINIS3NS_PORT` | `4599` | HTTP port |
| `MINIS3NS_GRPC_PORT` | `4600` | Pub/Sub gRPC port |
| `MINIS3NS_PARITY` | `strict` | `strict` \| `warn` \| `off` — how S3NS restrictions are treated |
| `MINIS3NS_PERSIST` | unset | keep state across restarts |
| `MINIS3NS_STATE_DIR` | `.minis3ns` | state, objects, DuckDB file and certificates |
| `MINIS3NS_TRANSPARENT` | unset | serve `https://*.s3nsapis.fr` on `:443` |
| `MINIS3NS_LOG_LEVEL` | `info` | log verbosity |

## Control plane

| Endpoint | Purpose |
|---|---|
| `GET /_minis3ns/health` | version, universe, parity mode, emulated services |
| `POST /_minis3ns/reset` | wipe all state — call it between tests |
| `GET /_minis3ns/catalog` | the S3NS product catalog with availability |
| `GET /_minis3ns/routes` | every registered route template |
| `POST /_minis3ns/seed` | create a project, a service account and usable credentials |

## Architecture

Clean Architecture, dependencies point inward only:

```
minis3ns/
  domain/           universe, catalog, IAM policy, errors, names — no framework imports
  application/      use cases, ports, S3NS parity rules
  infrastructure/   ASGI gateway, routing, gRPC, persistence, object store, DuckDB, TLS
  interfaces/       minis3ns CLI, s3nslocal, config generators
```

`domain/catalog.py` is the single source of truth: routing, Service Usage, the `catalog`
command and the Terraform/gcloud generators are all derived from it, so adding a service is a
descriptor plus a use-case module.

Requests are dispatched by **`Host` header** first (transparent mode), then by **URL path**
(override mode) — unlike an AWS emulator, there is no signed credential scope to read.

## Development

```bash
pip install -e ".[dev,grpc,conformance]"
pytest                      # unit, parity and conformance
black . && isort . && flake8 .
```

Two suites do the real work.

**Conformance** drives a live emulator through the stock `google-cloud-storage`,
`google-cloud-pubsub`, `google-cloud-bigquery`, `google-cloud-compute` and
`google-cloud-container` clients — the only way to know the wire format, and the
universe-domain handling, is right.

**The IaC fixture** (`tests/tofu/`) provisions a VPC, subnetwork, firewall, C3 instance,
GKE Autopilot cluster, bucket, topic and dataset with real OpenTofu, then asserts
`tofu plan` is empty:

```bash
minis3ns serve &
cd tests/tofu && minis3ns tf-provider --project s3ns:demo-project > provider.tf
tofu init && tofu apply -auto-approve
tofu plan -detailed-exitcode      # must exit 0
tofu destroy -auto-approve
```

The no-drift assertion is the sharp one: any field the provider defaults but the emulator
does not return becomes a permanent in-place update. See `tests/tofu/README.md` for the bugs
it has already caught — including one that panicked the provider process outright.

## Security

minis3ns is a **development tool, not a security boundary**. It mints structurally valid but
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
