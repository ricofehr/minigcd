# minis3ns documentation

**minis3ns** is a local emulator for the Google Cloud services available on
[S3NS Cloud de Confiance](https://www.s3ns.io/) — the Thales × Google sovereign cloud qualified
SecNumCloud 3.2. One Python process, one port, and the subset of Google Cloud APIs that S3NS
actually exposes.

It is not a generic GCP emulator. Cloud de Confiance runs Google's code in a **separate
universe**, and the differences are the part that breaks deployments:

| | Google Cloud | Cloud de Confiance |
|---|---|---|
| API domain | `storage.googleapis.com` | `storage.s3nsapis.fr` |
| Regions | dozens | **`u-france-east1` only**, zones `-a`/`-b`/`-c` |
| Project ids | `demo-project` | `s3ns:demo-project` |
| Identity | Cloud Identity | Workforce / Workload Identity Federation only |
| Catalog | ~200 products | ~45 products |

So minis3ns ships **guardrails that reject what S3NS rejects**. A multi-region bucket, an
`e2-medium`, a `pd-balanced` disk, a GKE Standard cluster, an HSM key — each fails locally,
at development time, with an error naming the restriction and the alternative:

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

Set `MINIS3NS_PARITY=warn` (or `off`) if you want a permissive GCP emulator instead.

## Install

minis3ns is not published on PyPI. Build it from the repository into a local virtual
environment — `pip install` runs the hatchling build declared in `pyproject.toml` and
installs the `minis3ns` and `s3nslocal` entry points into the venv:

```bash
git clone https://github.com/ricofehr/minis3ns.git && cd minis3ns
python3 -m venv .venv && source .venv/bin/activate
pip install .
```

Python 3.12 or newer is required. Add the optional extras you need — `".[grpc]"` plus
`google-cloud-pubsub` for the Pub/Sub gRPC listener, `-e ".[dev]"` for an editable install
with the test and lint toolchain.

Or run it in Docker:

```bash
docker compose up -d
curl localhost:4599/_minis3ns/health
```

> The container binds `0.0.0.0` and `docker-compose.yml` publishes 4599 and 4600 without a
> host restriction, so this makes the emulator reachable from your whole network — and on
> Linux, Docker's iptables rules bypass the host firewall. Anyone who can reach the port can
> read and write every emulated resource, and can point a Pub/Sub push subscription at an
> internal host. Publish as `127.0.0.1:4599:4599` unless you are on a private Docker network.

## Run

```bash
minis3ns serve      # http://127.0.0.1:4599, Pub/Sub gRPC on :4600
minis3ns doctor     # check the local setup
minis3ns catalog    # every S3NS product, and how it is served
```

## Use

Point your tooling at the emulator. Every service is reachable at
`http://localhost:4599/<service>/<version>/…` — the synthetic `/<service>` root is what
disambiguates a dozen APIs that all share a bare `/v1/projects` path on one port.

**Terraform / OpenTofu**

```bash
minis3ns tf-provider --project s3ns:demo-project > provider.tf
tofu init && tofu apply
```

**gcloud**

```bash
minis3ns gcloud-config | bash    # writes into your active configuration
```

**Python**

```python
from google.api_core.client_options import ClientOptions
from google.auth.credentials import AnonymousCredentials
from google.cloud import storage

credentials = AnonymousCredentials()
credentials._universe_domain = "s3nsapis.fr"   # must match the client

client = storage.Client(
    project="s3ns:demo-project",
    credentials=credentials,
    client_options=ClientOptions(
        api_endpoint="http://localhost:4599", universe_domain="s3nsapis.fr"
    ),
)
```

> **Gotcha.** The Google SDKs compare `credentials.universe_domain` against the client's
> configured `universe_domain` and abort on mismatch — the most common reason a naive endpoint
> override fails against a sovereign cloud. Set both, or use a credentials file from
> `minis3ns seed`, which carries `"universe_domain": "s3nsapis.fr"`.

`minis3ns env` prints every variable the client libraries read directly, including
`PUBSUB_EMULATOR_HOST`.

There is also a **transparent mode** that serves `https://*.s3nsapis.fr` from localhost so
unmodified application code runs untouched — see the
[repository README](../README.md#transparent-mode).

## Services

One page per emulated API. Each covers what the service is, what Cloud de Confiance changes
about it, what minis3ns actually implements (and where it stops), and a Terraform example.

Most examples both validate against the emulator and provision on S3NS. Where the Terraform
provider cannot be pointed at the emulator for a resource, the page splits into **Validate
against minis3ns** (a verified `curl`) and **Provision on S3NS** (the real HCL) and says why —
see [known Terraform limitations](../README.md#known-terraform-limitations).

### Access and resource management

| Service | Endpoint |
|---|---|
| [Resource Manager](access-and-resource-management/cloudresourcemanager.md) | `cloudresourcemanager.s3nsapis.fr` |
| [Identity and Access Management](access-and-resource-management/iam.md) | `iam.s3nsapis.fr` |
| [Service Account Credentials](access-and-resource-management/iamcredentials.md) | `iamcredentials.s3nsapis.fr` |
| [Security Token Service](access-and-resource-management/sts.md) | `sts.s3nsapis.fr` |
| [Service Usage](access-and-resource-management/serviceusage.md) | `serviceusage.s3nsapis.fr` |
| [API Keys](access-and-resource-management/apikeys.md) | `apikeys.s3nsapis.fr` |
| [Access Context Manager](access-and-resource-management/accesscontextmanager.md) | `accesscontextmanager.s3nsapis.fr` |
| [Organization Policy Service](access-and-resource-management/orgpolicy.md) | `orgpolicy.s3nsapis.fr` |
| [Access Transparency](access-and-resource-management/accessapproval.md) | `accessapproval.s3nsapis.fr` |
| [API Discovery Service](access-and-resource-management/discovery.md) | `discovery.s3nsapis.fr` |
| [Essential Contacts](access-and-resource-management/essentialcontacts.md) | `essentialcontacts.s3nsapis.fr` |
| [Cloud Quotas](access-and-resource-management/cloudquotas.md) | `cloudquotas.s3nsapis.fr` |

### Compute

| Service | Endpoint |
|---|---|
| [Compute Engine](compute/compute.md) | `compute.s3nsapis.fr` |
| [Google Kubernetes Engine](compute/container.md) | `container.s3nsapis.fr` |
| [Cloud Run](compute/run.md) | `run.s3nsapis.fr` |

### Storage

| Service | Endpoint |
|---|---|
| [Cloud Storage](storage/storage.md) | `storage.s3nsapis.fr` |
| [Storage Transfer Service](storage/storagetransfer.md) | `storagetransfer.s3nsapis.fr` |
| [Filestore](storage/file.md) | `file.s3nsapis.fr` |

### Data analytics

| Service | Endpoint |
|---|---|
| [BigQuery](data-analytics/bigquery.md) | `bigquery.s3nsapis.fr` |
| [Pub/Sub](data-analytics/pubsub.md) | `pubsub.s3nsapis.fr` |
| [BigQuery Reservation](data-analytics/bigqueryreservation.md) | `bigqueryreservation.s3nsapis.fr` |
| [Lakehouse for Apache Iceberg](data-analytics/biglake.md) | `biglake.s3nsapis.fr` |
| [Managed Service for Apache Airflow](data-analytics/composer.md) | `composer.s3nsapis.fr` |

### Databases

| Service | Endpoint |
|---|---|
| [Cloud SQL](databases/sqladmin.md) | `sqladmin.s3nsapis.fr` |

### Development and deployment

| Service | Endpoint |
|---|---|
| [Artifact Registry](development-and-deployment/artifactregistry.md) | `artifactregistry.s3nsapis.fr` |

### Networking

| Service | Endpoint |
|---|---|
| [Cloud DNS](networking/dns.md) | `dns.s3nsapis.fr` |
| [Service Directory](networking/servicedirectory.md) | `servicedirectory.s3nsapis.fr` |

### Observability and monitoring

| Service | Endpoint |
|---|---|
| [Cloud Logging](observability-and-monitoring/logging.md) | `logging.s3nsapis.fr` |
| [Cloud Monitoring](observability-and-monitoring/monitoring.md) | `monitoring.s3nsapis.fr` |

### Security

| Service | Endpoint |
|---|---|
| [Cloud Key Management Service](security/cloudkms.md) | `cloudkms.s3nsapis.fr` |
| [Secret Manager](security/secretmanager.md) | `secretmanager.s3nsapis.fr` |

## Where products live

Eighteen catalogued Cloud de Confiance products have no endpoint of their own — they are
resources inside another API, which is how Google organises them. If you are looking for one of
these, follow the link:

| Product | Documented in |
|---|---|
| Hyperdisk, Cloud GPUs, Shielded VM, Container-Optimized OS | [Compute Engine](compute/compute.md) |
| Virtual Private Cloud, Cloud Load Balancing, Google Cloud Armor, Cloud Next Generation Firewall | [Compute Engine](compute/compute.md) |
| Cloud NAT, Cloud Router, Cloud VPN, Cloud Interconnect, Network Service Tiers, Private Service Connect | [Compute Engine](compute/compute.md) |
| VPC Service Controls | [Access Context Manager](access-and-resource-management/accesscontextmanager.md) |
| Cloud Audit Logs | [Cloud Logging](observability-and-monitoring/logging.md) |
| Workforce / Workload Identity Federation | [Security Token Service](access-and-resource-management/sts.md) |

The Cloud Code IDE plugins are in the S3NS catalog but have no API surface, so there is nothing
to emulate.

Three more products are in the catalog but not emulated yet. Enabling them succeeds, and calls to
them answer 501 `UNIMPLEMENTED`; they have no page here until they are emulated:

| Product | Endpoint |
|---|---|
| Bigtable | `bigtableadmin` |
| Gemini Enterprise Agent Platform | `aiplatform` |
| Managed Service for Apache Spark | `dataproc` |

## What minis3ns is not

It is a **development tool, not a security boundary**. It mints structurally valid but
unverifiable tokens, accepts any credential, and never checks authorization —
`testIamPermissions` answers yes to everything so Terraform plans stay clean. Do not expose it
beyond localhost.

It is also **not a containment boundary**. A few Terraform resources ignore their
`*_custom_endpoint` and send requests to the real, publicly resolving `*.s3nsapis.fr` — most
notably `google_service_account`. Pointing the provider at localhost does not guarantee your
traffic stays there; see [IAM](access-and-resource-management/iam.md) and
[known Terraform limitations](../README.md#known-terraform-limitations).

Most services are **control-plane only**: a VM never boots, a GKE cluster has no Kubernetes API,
no database listens behind a Cloud SQL instance, and `docker push` does not reach Artifact
Registry. Two are genuinely real — BigQuery runs queries on DuckDB, and Cloud KMS performs real
cryptography (with unprotected keys). Each service page says exactly where its line is.

For architecture, transparent mode, configuration variables and the security model, see the
[repository README](../README.md).
