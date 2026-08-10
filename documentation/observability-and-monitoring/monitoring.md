# Cloud Monitoring

> **Endpoint** `monitoring.s3nsapis.fr` · **Version** `v3` · **Local root** `/monitoring/v3/`
> **Terraform** `monitoring_custom_endpoint` · **gcloud** `api_endpoint_overrides/monitoring`

## What it is

Cloud Monitoring collects metrics as **time series**, described by **metric descriptors** and
attached to **monitored resources**. Alerting policies and dashboards are built on top.

## On Cloud de Confiance

- **Single region.** Metrics are stored in `u-france-east1`; there is no global metrics scope
  spanning regions.
- A monitoring scope covers projects in your tenancy only — you cannot add a Google Cloud
  project to it.
- Third-party integrations that would send data outside the platform are not available, which
  follows from the sovereignty guarantee rather than from a product decision.

Source: <https://documentation.s3ns.fr/monitoring/docs/tpc-differences>

## In minis3ns

Implemented: `timeSeries.create` and `timeSeries.list`, metric descriptor CRUD, and the
monitored-resource descriptor list.

Written points are stored and returned with their labels and intervals, so a test can assert
that an application emitted the metric it was supposed to, with the right resource labels.

**No aggregation and no alerting.** `timeSeries.list` returns the points as written — the
`aggregation` parameters (alignment period, per-series aligner, cross-series reducer) are not
applied, so a query asking for a 60-second mean gets raw points back. There are no alert
policies, no notification channels, no uptime checks and no dashboards; `google_monitoring_alert_policy`
has no endpoint here.

That makes this the thinnest of the emulated services relative to its real counterpart. It is
enough to verify that your instrumentation writes correctly formed metrics, and not enough to
test an alerting rule.

## Terraform

```hcl
resource "google_monitoring_metric_descriptor" "queue_depth" {
  project      = "s3ns:docs-demo-project"
  type         = "custom.s3nsapis.fr/docs/queue_depth"
  display_name = "Docs queue depth"
  description  = "Pending items in the docs worker queue"
  metric_kind  = "GAUGE"
  value_type   = "INT64"

  labels {
    key         = "queue"
    value_type  = "STRING"
    description = "Queue name"
  }
}
```

Custom metric types are prefixed `custom.s3nsapis.fr/`, not `custom.googleapis.com/`.

To write a point against the descriptor:

```bash
curl -s -X POST localhost:4599/monitoring/v3/projects/s3ns:docs-demo-project/timeSeries \
  -H 'Content-Type: application/json' \
  -d '{"timeSeries":[{
        "metric":{"type":"custom.s3nsapis.fr/docs/queue_depth","labels":{"queue":"docs"}},
        "resource":{"type":"global","labels":{"project_id":"s3ns:docs-demo-project"}},
        "points":[{"interval":{"endTime":"2026-08-10T12:00:00Z"},
                   "value":{"int64Value":"7"}}]}]}'
```
