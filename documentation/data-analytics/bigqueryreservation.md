# BigQuery Reservation

> **Endpoint** `bigqueryreservation.s3nsapis.fr` · **Version** `v1` · **Local root** `/bigqueryreservation/v1/`
> **Terraform** `bigquery_reservation_custom_endpoint` · **gcloud** `api_endpoint_overrides/bigqueryreservation`

## What it is

BigQuery's capacity model. You buy slots as a **capacity commitment**, carve them into
**reservations**, and point workloads at a reservation with an **assignment**. Without it,
queries run on-demand and are billed by bytes scanned.

## On Cloud de Confiance

- **Single region**, so every commitment and reservation lives in `u-france-east1`
  (`single-region`). There is no multi-region reservation and no cross-region capacity sharing.
- **Committed use discounts are unavailable** — the commitment plans exist as a capacity
  mechanism rather than a discount one.
- Editions follow BigQuery's, with Enterprise Plus as the S3NS default.

Source: <https://documentation.s3ns.fr/bigquery/docs/tpc-differences>

## In minis3ns

Capacity commitments and reservations are full CRUD. Assignments support create, list, delete
and `move`, plus `searchAllAssignments`; there is no per-assignment get or patch.

The emulator **tracks the arithmetic**, which is the part worth testing: reservations cannot
collectively hand out more slots than the commitments in that location bought, and the refusal
names the numbers.

```console
$ curl -X POST ".../reservations?reservationId=r2" -d '{"slotCapacity":600}'
{"error":{"message":"Reserving 600 slots would allocate 1200 of the 1000 slots purchased in
  u-france-east1. Buy a larger capacity commitment or shrink another reservation."}}
```

Over-allocating slots is exactly the mistake this API exists to prevent, and it is cheap to
reproduce. If no commitment exists, capacity is not policed — that is on-demand, effectively.

A reservation with assignments cannot be deleted until they are removed, matching the real API.

Nothing is metered: no query consumes a slot, so a reservation never fills up.

## Terraform

```hcl
resource "google_bigquery_capacity_commitment" "annual" {
  location          = "u-france-east1"
  slot_count        = 1000
  plan              = "ANNUAL"
  edition           = "ENTERPRISE_PLUS"
  enforce_single_admin_project_per_org = "FALSE"
}

resource "google_bigquery_reservation" "etl" {
  name              = "docs-etl"
  location          = "u-france-east1"
  slot_capacity     = 600
  edition           = "ENTERPRISE_PLUS"
  ignore_idle_slots = false
}
```

Raise `slot_capacity` above the committed 1000 and the apply fails locally with the message
above.
