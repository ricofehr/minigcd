# Design

## Context

See proposal.md for the motivation. The seven products are already `ServiceDescriptor`s in
`minis3ns/domain/catalog.py`, with `availability = PLANNED`, no routing patterns and no
endpoints. That is why the gateway answers 501 for them. Every emulated product follows the
same layout, and these seven follow it too:

```
domain/catalog.py               descriptor: EMULATED, native patterns, tf + gcloud endpoints
application/parity.py           check_* methods + allow-list constants, one per S3NS rule
application/services/<key>.py   use-case class (ServiceDeps injected, IamPolicyMixin if IAM)
infrastructure/http/routes/<key>.py   Router(<key>) mapping REST paths onto the use case
context.py                      one field + construction line
documentation/<category>/<key>.md     four sections, pinned by tests/test_documentation.py
tests/test_<key>.py             through the ASGI test client, synthetic paths
```

The S3NS differences pages were re-read on 2026-11-03. The Cloud Run page was last updated
2026-10-30, and the Secret Manager, Filestore, Composer, Storage Transfer and Quotas pages
2026-10-26. All of them agree with the rule table in `infra-modules`. Points worth recording:

- **Cloud Run.** Deterministic URLs use `s3nsrun.fr`, not `run.app`.
- **Filestore.** Managed Microsoft AD is also unavailable.
- **Storage Transfer.** S3-compatible sources need an agent.
- **Essential Contacts.** The page lists the categories but no S3NS-specific restriction.
  `TECHNICAL_INCIDENTS` is absent from it, which is the `contacts-category` rule.

## Goals / Non-Goals

**Goals:**
- Every `infra-modules` example for the seven modules applies, re-plans with no drift and
  destroys against minis3ns. That example is the acceptance bar for "enough surface".
- Each rule id raised by minis3ns matches the one raised by the matching `infra-modules`
  precondition, character for character.

**Non-Goals:**
- **Runtime behaviour.** No container, Airflow or transfer runs, and executions are synthetic.
- **Rules that `infra-modules` does not raise**, even when the page documents them:
  - Filestore `directoryServices` (Managed AD);
  - Composer's high-resilience workload minimums. `infra-modules` checks them only as part
    of `composer-resilience`, and the API does not reject them. They could be added later
    under the same rule id.
- **Python client conformance tests.** None of the seven `google-cloud-*` clients is a
  dependency today, and adding seven is out of proportion. Terraform is the client that
  matters downstream.

## Decisions

### One capability per product, rules inside it
Each product's spec owns both its emulation and its S3NS rules. `parity-guardrails` stays
the home of the cross-cutting compute and networking rules.
- **Alternative:** add the 16 rules to `parity-guardrails`. That spec would mix seven
  unrelated products, and a product's behaviour would be split across two specs.

### Checks live in `ParityRules`, like every existing rule
The new rules are `check_run_template`, `check_run_service`, `check_secret_replication`,
`check_filestore_instance`, `check_composer_config`, `check_transfer_job`,
`check_contact_categories` and `check_quota_dimensions`, plus `check_run_resource` (Binary
Authorization on a service or job), `check_regional_location` (`single-region` refusing zones
too) and `check_filestore_capacity`. The allow-lists sit beside them as
module constants: `FILESTORE_TIERS`, `FILESTORE_CAPACITY_GB`, `COMPOSER_IMAGE_PREFIX`,
`CONTACT_CATEGORIES`, and so on. Every rule then goes through `_violation`, so `warn` and
`off` modes and the `details[].rule` payload behave the same. `tests/test_documentation.py`
also reads rule ids from `parity.py`.
- **Alternative:** a parity module per product. That would break the single place that
  `test_documentation` and the README table mirror. `parity.py` grows by about 250 lines,
  which is acceptable for now. Splitting it is a refactor of its own.

### One shared helper for a finished long-running operation
`artifactregistry`, `accesscontextmanager` and `federation` each build a finished
`google.longrunning.Operation` in their own private helper. Cloud Run, Filestore and Composer
would make three more copies, which is past the rule of three. A new helper,
`domain/operation.py: done_operation(name, response, metadata=None)`, returns
`{"name", "done": true, "response": {...@type...}, "metadata"}`, and the existing three
callers switch to it.

A finished operation is never stored. The provider's operation waiters return as soon as
`done` is true, so they never poll it. `GET .../operations/<id>` still answers with a finished
operation, for the gcloud and client libraries that do poll.
- **Alternative:** store operations, as GKE and Compute do. Those APIs have their own
  operation shapes that the provider polls. These three do not need that.

### Routing
- **Native patterns.** Each product claims only the collection roots that no other API
  serves:
  - Run: `/v2/projects/*/locations/*/services` and `/jobs`;
  - Secret Manager: `/v1/projects/*/secrets` and `/v1/projects/*/locations/*/secrets`;
  - Filestore: `/v1/projects/*/locations/*/instances`;
  - Composer: `/v1/projects/*/locations/*/environments`;
  - Storage Transfer: `/v1/transferJobs` and `/v1/projects/*/agentPools`;
  - Essential Contacts: `/v1/{projects,folders,organizations}/*/contacts`;
  - Quotas: `/v1/{projects,folders,organizations}/*/locations/*/quotaPreferences`
    (`quotaInfos` is not emulated).
- **Operation paths** (`/v1/projects/*/locations/*/operations`) are ambiguous between
  products. They resolve only through the synthetic root (`/file/v1/...`), which is what the
  generated configuration sends.
- **Test cases.** New routing cases go into `tests/test_domain.py`.

### Endpoints
| Product | Terraform argument | Version in endpoint | gcloud override |
|---|---|---|---|
| Cloud Run | `cloud_run_v2_custom_endpoint` | yes (`v2/`) | `run` |
| Secret Manager | `secret_manager_custom_endpoint`, alias `secret_manager_regional_custom_endpoint` | yes | `secretmanager` |
| Filestore | `filestore_custom_endpoint` | yes | `file` |
| Composer | `composer_custom_endpoint` | yes | `composer` |
| Storage Transfer | `storage_transfer_custom_endpoint` | yes | `storagetransfer` |
| Essential Contacts | `essential_contacts_custom_endpoint` | yes | `essentialcontacts` |
| Cloud Quotas | `cloud_quotas_custom_endpoint` | yes | `cloudquotas` |

Secret Manager regional uses the existing `terraform_endpoint_aliases` mechanism, the same
way IAM uses it for workforce pools.

All eight argument names were verified against provider 8.9.0 with `tofu providers schema -json` (task 1.1).

The handwritten Composer and Storage Transfer clients may strip or re-append the version.
`ServiceDescriptor.to_native` already absorbs a doubled version, and inserts a missing one
only for services with a native root. Neither product has a native root, so if one of them
sends an unversioned path, its routes are registered without the version. The tofu fixture
settles this.

### Resource shapes chosen to avoid drift
- **Cloud Run** returns `uri`, `urls`, `uid`, `generation`, `observedGeneration`,
  `latestReadyRevision`, `latestCreatedRevision`, `terminalCondition` (Ready, succeeded),
  `conditions`, `reconciling: false`, and `etag`. Template fields are echoed exactly.
  Defaults the provider marks as computed, such as `launchStage`, `traffic` (100% to the
  latest revision), `ingress`, `template.maxInstanceRequestConcurrency` and `timeout`, are
  filled the way the real API fills them.
- **Composer** fills `config.gkeCluster`, `config.dagGcsPrefix`, `config.airflowUri` and
  `airflowByoidUri`, and defaults the size and resilience mode. `infra-modules` sets both, so
  no drift in either direction.
- **Storage Transfer.** `name` is `transferJobs/<id>`, either generated or the one supplied.
  `projectId` is required. Deletion is `PATCH status=DELETED`, after which the job no longer
  lists, while `GET` still returns it with status `DELETED`. That is what the provider's read
  checks before forgetting the job.
- **Secret versions.** The payload is kept base64-encoded in the state store, beside the
  version, with `dataCrc32c` echoed when sent. `:access` returns `{name, payload}`. This is
  the only stored data plane.
- **Cloud Quotas** echoes the preference and sets `quotaConfig.grantedValue` to the preferred
  value, with `reconciling: false`. There is no delete, because the real API has none: the
  provider's destroy only removes the resource from state.

### Project handling
Routes call `context.ensure_project` like existing services, so `project-prefix` and
auto-creation behave the same. Storage Transfer takes the project from `projectId` in the
body or the query, so it calls `check_project_id` explicitly.

## Risks / Trade-offs

- **[Risk] Provider-computed fields the emulator omits show up as drift.** Cloud Run v2 has
  many of them. → Mitigation: the tofu fixture runs `plan -detailed-exitcode` after apply.
  Fields are added until it reports no drift, which is the same loop that caught the GKE
  panic and the NAT `type`.
- **[Risk] The handwritten Composer and Storage Transfer clients build URLs differently.**
  → Mitigation: the fixture settles it, and `to_native` already absorbs a doubled version.
- **[Risk] `parity.py` grows past 1000 lines.** → Accepted for consistency with the existing
  rules. Splitting it is a separate refactor.
- **[Trade-off] Synthetic executions and granted quotas** make a test look healthier than
  production: the job never really ran, and the quota increase would need a support ticket.
  → The documentation pages say so explicitly.

## Migration Plan

This change is additive for clients. The only observable change: requests that answered 501
for the seven products now succeed or fail with a parity rule. Rollback means reverting the
merge.

Downstream, `infra-modules` bumps `MINIS3NS_REF` to the merge commit and moves the seven
matrix entries from `plan` to `apply`, in its own MR.
