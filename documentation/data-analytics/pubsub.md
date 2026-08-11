# Pub/Sub

> **Endpoint** `pubsub.s3nsapis.fr` · **Version** `v1` · **Local root** `/pubsub/v1/`
> **Terraform** `pubsub_custom_endpoint` · **gcloud** `api_endpoint_overrides/pubsub`
> **gRPC** `PUBSUB_EMULATOR_HOST=localhost:4600`

## What it is

Asynchronous messaging: publishers send to a topic, subscribers read from a subscription
attached to it, either by pulling or by having messages pushed to an HTTP endpoint.

## On Cloud de Confiance

- **Single region.** Google Cloud's Pub/Sub is a global service that stores messages in the
  region nearest the publisher and can survive a regional outage; here it is one region, so
  message storage policy is not something you configure and there is no cross-region failover.
- Everything else — topics, subscriptions, ordering, dead-letter policies, retention — behaves
  as it does on Google Cloud.

Source: <https://documentation.s3ns.fr/pubsub/docs/tpc-differences>

## In minis3ns

The most fully emulated service in the catalog, and the only one served over **both REST and
gRPC**. `PUBSUB_EMULATOR_HOST` is honoured, so the stock client libraries — which use gRPC by
default — work with no code change at all.

Implemented over REST: topic and subscription CRUD, `publish`, `pull`, `acknowledge`,
`modifyAckDeadline`, `seek`, `getIamPolicy`/`setIamPolicy`/`testIamPermissions` on topics and
subscriptions alike, and **push delivery** to a configured `pushEndpoint`.

A subscription keeps its `deadLetterPolicy` and `retryPolicy`, and a topic keeps its
`kmsKeyName` — recorded, not honoured, since messages live in memory and nothing is encrypted
at rest. All three are omitted unless asked for, because real Pub/Sub returns none of them on
a plain subscription and echoing an empty block back is drift on every plan. The dead-letter
topic is not looked up: real Pub/Sub accepts one in another project, or one created later in
the same apply.

**Dead lettering does not happen.** The policy is stored and returned, so a configuration
round-trips, but no message is ever moved to the dead-letter topic however often it is
redelivered — `maxDeliveryAttempts` is not counted against.

The gRPC server is narrower than the REST surface: it covers the create/get/list/delete and
publish/pull/ack path the client libraries use, but not `Seek`, the `Update*` methods or
`ModifyPushConfig`, and a gRPC `Publish` does not trigger push delivery. Use REST for those.

The delivery semantics are real, not stubbed: a pulled message that is not acknowledged before
its deadline is redelivered, so you can test that your consumer's ack handling is correct
rather than assuming it.

Push delivery happens when you publish over REST — there is no background dispatcher, so a
message is pushed synchronously during the `publish` call.

> **Security note.** Push subscriptions post to **whatever `pushEndpoint` you configure**, with
> no domain-ownership check. That is inherent to emulating push locally, but it means a push
> subscription can reach any host the emulator can reach. Keep it in mind on a shared network.

## Terraform

```hcl
resource "google_pubsub_topic" "events" {
  name = "docs-events"
}

resource "google_pubsub_subscription" "worker" {
  name  = "docs-worker"
  topic = google_pubsub_topic.events.name

  ack_deadline_seconds       = 20
  message_retention_duration = "600s"
}
```

To exercise the round trip after applying, publish and pull with the gRPC client:

```bash
export PUBSUB_EMULATOR_HOST=localhost:4600
python -c "
from google.cloud import pubsub_v1
p = pubsub_v1.PublisherClient()
p.publish('projects/s3ns:docs-demo-project/topics/docs-events', b'bonjour').result()
"
```
