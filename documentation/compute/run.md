# Cloud Run

> **Endpoint** `run.s3nsapis.fr` · **Version** `v2` · **Local root** `/run/v2/`
> **Terraform** `cloud_run_v2_custom_endpoint` · **gcloud** `api_endpoint_overrides/run`

## What it is

Serverless containers. A service runs a container image behind an HTTPS URL and scales its
instances with traffic. A job runs the same kind of image to completion, as one or more tasks,
each time it is executed.

## On Cloud de Confiance

- **No GPUs** on services or jobs (`run-accelerator`).
- **Second-generation execution environment only** (`run-execution-environment`).
- **Direct VPC egress only.** Serverless VPC Access connectors do not exist
  (`run-vpc-egress`). Reaching the internet needs Direct VPC egress plus Cloud NAT.
- **No Identity-Aware Proxy** (`run-iap`) and **no Binary Authorization**
  (`run-binary-authorization`).
- **Deterministic URLs only**, on `s3nsrun.fr` instead of `run.app`:
  `https://<service>-<project-number>.u-france-east1.s3nsrun.fr`. That caps a service name at
  50 characters (`run-service-name`).
- Also unavailable: deploy from source, functions, worker pools, domain mappings,
  multi-region services, Cloud Scheduler and Eventarc triggers.

Source: <https://documentation.s3ns.fr/run/docs/tpc-differences>

## In minis3ns

Implemented: services and jobs (create, get, list, update, delete, IAM), `jobs:run`, and
executions (get, list). Mutations return an operation that is already `done`. A service is
born ready, with a deterministic S3NS URL, a revision and 100% of traffic on the latest
revision. An update bumps the `generation` and keeps the URL. The rules run on create and on
update, and the location must be `u-france-east1` (`single-region`).

**No container runs.** The URL answers nothing. `jobs:run` records an execution whose tasks
have all succeeded at once, and revisions are names, not resources you can list.

## Terraform

### Validate against minis3ns

```hcl
resource "google_cloud_run_v2_service" "web" {
  name                = "docs-web"
  location            = "u-france-east1"
  deletion_protection = false

  template {
    containers {
      image = "u-france-east1-docker.pkg.dev/s3ns:docs-demo-project/apps/web:1"
    }
    vpc_access {
      network_interfaces {
        network    = "docs-vpc"
        subnetwork = "docs-subnet"
      }
    }
  }
}

resource "google_cloud_run_v2_job" "batch" {
  name                = "docs-batch"
  location            = "u-france-east1"
  deletion_protection = false

  template {
    task_count = 2
    template {
      containers {
        image = "u-france-east1-docker.pkg.dev/s3ns:docs-demo-project/apps/batch:1"
      }
    }
  }
}
```

### Provision on S3NS

The same resources. Push the images to your own Artifact Registry first: S3NS deploys only
from a registry it can reach.
