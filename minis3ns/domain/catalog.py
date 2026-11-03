"""The S3NS product catalog — the single source of truth for the whole emulator.

Routing, Service Usage, the ``minis3ns catalog`` command and the Terraform/gcloud generators
are all derived from this list, so adding a service is a data change plus a use-case module.

Catalog contents mirror https://documentation.s3ns.fr/products.

Two path shapes reach the gateway, and both normalise to the *native* path the real API
would see:

``native``
    What the client sends when it believes it is talking to ``storage.s3nsapis.fr``:
    ``/storage/v1/b``, ``/v1/projects/p/topics/t``. Used in transparent mode, and in
    override mode whenever the native root is unambiguous (``/storage``, ``/bigquery``...).

``synthetic``
    ``/<key>/<version>/...``, e.g. ``/pubsub/v1/projects/p/topics/t``. Needed because a
    dozen S3NS APIs all live under a bare ``/v1/projects`` and cannot be told apart by path
    alone on a shared port. The generated Terraform and gcloud configuration uses this form.

The catalog page lists *products*, not APIs, and the two do not correspond one-to-one:
Hyperdisk, Cloud Armor and Cloud NAT are all Compute Engine, and the Cloud Code plugins have
no API at all. :data:`PRODUCTS` records those so the catalog output stays a faithful mirror
of the S3NS product list without inventing endpoints nobody calls.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from functools import lru_cache

from .universe import S3NS, Universe


class Availability(Enum):
    """How far the emulator goes for a product that S3NS offers."""

    EMULATED = "emulated"
    """Requests are served with real behaviour."""

    PLANNED = "planned"
    """In the S3NS catalog, not implemented here yet: requests get a clear UNIMPLEMENTED."""


@dataclass(frozen=True)
class ServiceDescriptor:
    """One S3NS API and everything the emulator needs to know about it."""

    key: str
    """Short internal id and synthetic path root, e.g. ``storage``."""

    title: str
    host_prefix: str
    """Left-most label of the API endpoint, e.g. ``storage`` in ``storage.s3nsapis.fr``."""

    native_root: str
    """Path root the real API serves under: ``/storage`` for GCS, ``""`` for Pub/Sub."""

    versions: tuple[str, ...]
    category: str
    unambiguous_native_prefixes: tuple[str, ...] = ()
    """Native prefixes distinctive enough to route on without a Host header."""

    native_patterns: tuple[str, ...] = ()
    """Segment patterns for natives that a prefix cannot separate.

    GKE lives at ``/v1/projects/*/locations/*``: the bare ``/v1/projects`` root is shared
    with Pub/Sub, IAM and Service Usage, so only the ``locations`` segment tells them apart.
    The stock ``google-cloud-container`` client sends exactly this path.

    ``*`` matches one path segment, never across ``/`` — a glob that crossed separators also
    swallowed ``/v1/projects/p/secrets/s/locations/x``, which belongs to another API.
    """

    availability: Availability = Availability.PLANNED
    terraform_endpoint: str | None = None
    """Name of the ``*_custom_endpoint`` provider argument, when the provider has one."""

    terraform_endpoint_aliases: tuple[str, ...] = ()
    """Further provider arguments that reach the same API.

    One endpoint can back several arguments, and setting only the obvious one silently does
    nothing. ``google_iam_workforce_pool`` reads ``iam_workforce_pool_custom_endpoint`` and
    ``google_iam_workload_identity_pool`` reads ``iam_beta_custom_endpoint``; neither responds
    to ``iam_custom_endpoint``, so both requests go to the real host instead.
    """

    terraform_endpoint_has_version: bool = True
    """Whether the provider expects the version in that endpoint.

    Most services want ``.../storage/v1/``. The container provider appends ``v1/`` itself, so
    including it there yields a doubled ``/v1/v1/`` path.
    """

    gcloud_override: str | None = None
    """Name used in ``gcloud config set api_endpoint_overrides/<name>``."""

    def service_name(self, universe: Universe = S3NS) -> str:
        """The Service Usage identifier, e.g. ``storage.s3nsapis.fr``."""
        return universe.endpoint(self.host_prefix)

    @property
    def is_emulated(self) -> bool:
        return self.availability is Availability.EMULATED

    @property
    def synthetic_root(self) -> str:
        return f"/{self.key}"

    @property
    def default_version(self) -> str:
        return self.versions[0]

    def to_native(self, path: str) -> str:
        """Rewrite a synthetic path into the native one, e.g. ``/pubsub/v1/x`` -> ``/v1/x``.

        Three normalisations, all forced by the same thing: the Terraform provider bundles
        handwritten and generated clients that disagree about what a ``*_custom_endpoint``
        contains, and both shapes arrive at the same synthetic root. Cloud SQL has one of each.

        *Idempotent in the native root* — the handwritten Cloud SQL client appends
        ``sql/v1beta4/`` itself, which without this produced
        ``/sql/v1beta4/sql/v1beta4/projects/...``.

        *A repeated version is collapsed* — the Cloud Monitoring client appends ``v3/`` to an
        endpoint that already ends in it, giving ``/v3/v3/projects/...``.

        *A missing version is inserted* — the generated Cloud SQL client appends only
        ``projects/...``, giving ``/sql/projects/...``. Rather than register every route
        twice, the version is filled in here.
        """
        tail = path[len(self.synthetic_root) :]
        if self.native_root and _matches(tail, self.native_root):
            tail = tail[len(self.native_root) :]
        for version in self.versions:
            if tail.startswith(f"/{version}/{version}/"):
                tail = tail[len(version) + 1 :]
                break
        # Inserting a version is only safe for a service with a native root. Without one there
        # is no way to tell an unversioned resource path from a route that is legitimately
        # unversioned — STS serves ``POST /token`` beside ``POST /v1/token``, and rewriting the
        # first into the second sent an OAuth2 form body to the token-exchange handler.
        if self.native_root and tail.startswith("/") and tail.split("/", 2)[1] not in self.versions:
            tail = f"/{self.default_version}{tail}"
        return f"{self.native_root}{tail}"


@dataclass(frozen=True)
class Product:
    """A catalogued S3NS product that is not an API of its own.

    Either another product's API serves it (Cloud Armor is ``compute``) or it has no API at
    all (the Cloud Code IDE plugins). Recording both keeps ``minis3ns catalog`` honest: a
    developer looking for "Cloud NAT" finds it, and learns which endpoint to point at.
    """

    title: str
    category: str
    served_by: str | None
    """Key of the :class:`ServiceDescriptor` that serves it, or ``None`` for no API."""


E = Availability.EMULATED


def _svc(key: str, title: str, **kwargs) -> ServiceDescriptor:
    kwargs.setdefault("host_prefix", key)
    kwargs.setdefault("native_root", "")
    kwargs.setdefault("versions", ("v1",))
    return ServiceDescriptor(key=key, title=title, **kwargs)


CATALOG: tuple[ServiceDescriptor, ...] = (
    # --- Access and resource management -------------------------------------------------
    _svc(
        "cloudresourcemanager",
        "Resource Manager",
        versions=("v3", "v1"),
        category="Access and resource management",
        availability=E,
        unambiguous_native_prefixes=("/v3/projects", "/v3/folders"),
        terraform_endpoint="resource_manager_custom_endpoint",
        gcloud_override="cloudresourcemanager",
    ),
    _svc(
        "iam",
        "Identity and Access Management",
        category="Access and resource management",
        availability=E,
        native_patterns=(
            "/v1/locations/*/workforcePools",
            "/v1/projects/*/locations/*/workloadIdentityPools",
        ),
        terraform_endpoint="iam_custom_endpoint",
        terraform_endpoint_aliases=(
            "iam_workforce_pool_custom_endpoint",
            "iam_beta_custom_endpoint",
        ),
        gcloud_override="iam",
    ),
    _svc(
        "iamcredentials",
        "Service Account Credentials",
        category="Access and resource management",
        availability=E,
        gcloud_override="iamcredentials",
    ),
    _svc(
        "sts",
        "Security Token Service",
        category="Access and resource management",
        availability=E,
        unambiguous_native_prefixes=("/v1/token", "/v1/introspect"),
    ),
    _svc(
        "serviceusage",
        "Service Usage",
        category="Access and resource management",
        availability=E,
        terraform_endpoint="service_usage_custom_endpoint",
        gcloud_override="serviceusage",
    ),
    _svc(
        "apikeys",
        "API Keys",
        versions=("v2",),
        category="Access and resource management",
        availability=E,
        terraform_endpoint="apikeys_custom_endpoint",
        gcloud_override="apikeys",
    ),
    _svc(
        "accesscontextmanager",
        "Access Context Manager",
        category="Access and resource management",
        availability=E,
        unambiguous_native_prefixes=("/v1/accessPolicies",),
        terraform_endpoint="access_context_manager_custom_endpoint",
        gcloud_override="accesscontextmanager",
    ),
    _svc(
        "orgpolicy",
        "Organization Policy Service",
        versions=("v2",),
        category="Access and resource management",
        availability=E,
        native_patterns=(
            "/v2/projects/*/policies",
            "/v2/folders/*/policies",
            "/v2/organizations/*/policies",
            "/v2/projects/*/constraints",
            "/v2/folders/*/constraints",
            "/v2/organizations/*/constraints",
            "/v2/organizations/*/customConstraints",
        ),
        terraform_endpoint="org_policy_custom_endpoint",
        gcloud_override="orgpolicy",
    ),
    _svc(
        "accessapproval",
        "Access Transparency",
        category="Access and resource management",
        availability=E,
        native_patterns=(
            "/v1/projects/*/approvalRequests",
            "/v1/folders/*/approvalRequests",
            "/v1/organizations/*/approvalRequests",
            "/v1/projects/*/accessApprovalSettings",
            "/v1/folders/*/accessApprovalSettings",
            "/v1/organizations/*/accessApprovalSettings",
        ),
        terraform_endpoint="access_approval_custom_endpoint",
        gcloud_override="accessapproval",
    ),
    # Not on the products page, but one of the twenty services a VPC-SC perimeter can
    # restrict, which needs an endpoint to name.
    _svc(
        "essentialcontacts",
        "Essential Contacts",
        category="Access and resource management",
        availability=E,
        native_patterns=(
            "/v1/projects/*/contacts",
            "/v1/folders/*/contacts",
            "/v1/organizations/*/contacts",
        ),
        terraform_endpoint="essential_contacts_custom_endpoint",
        gcloud_override="essentialcontacts",
    ),
    _svc(
        "cloudquotas",
        "Cloud Quotas",
        category="Access and resource management",
        availability=E,
        native_patterns=(
            "/v1/projects/*/locations/*/quotaPreferences",
            "/v1/folders/*/locations/*/quotaPreferences",
            "/v1/organizations/*/locations/*/quotaPreferences",
        ),
        terraform_endpoint="cloud_quotas_custom_endpoint",
        gcloud_override="cloudquotas",
    ),
    _svc(
        "discovery",
        "API Discovery Service",
        native_root="/discovery",
        category="Access and resource management",
        availability=E,
        unambiguous_native_prefixes=("/discovery/v1",),
    ),
    # --- Storage and data ---------------------------------------------------------------
    _svc(
        "storage",
        "Cloud Storage",
        native_root="/storage",
        category="Storage",
        availability=E,
        unambiguous_native_prefixes=("/storage/v1", "/upload/storage/v1", "/download/storage/v1"),
        terraform_endpoint="storage_custom_endpoint",
        gcloud_override="storage",
    ),
    _svc(
        "storagetransfer",
        "Storage Transfer Service",
        category="Storage",
        availability=E,
        unambiguous_native_prefixes=("/v1/transferJobs",),
        native_patterns=("/v1/projects/*/agentPools",),
        terraform_endpoint="storage_transfer_custom_endpoint",
        gcloud_override="storagetransfer",
    ),
    _svc(
        "file",
        "Filestore",
        category="Storage",
        availability=E,
        native_patterns=("/v1/projects/*/locations/*/instances",),
        terraform_endpoint="filestore_custom_endpoint",
        gcloud_override="file",
    ),
    _svc(
        "bigquery",
        "BigQuery",
        native_root="/bigquery",
        versions=("v2",),
        category="Data analytics",
        availability=E,
        unambiguous_native_prefixes=("/bigquery/v2",),
        terraform_endpoint="big_query_custom_endpoint",
        gcloud_override="bigquery",
    ),
    _svc(
        "pubsub",
        "Pub/Sub",
        category="Data analytics",
        availability=E,
        terraform_endpoint="pubsub_custom_endpoint",
        gcloud_override="pubsub",
    ),
    _svc(
        "bigqueryreservation",
        "BigQuery Reservation",
        category="Data analytics",
        availability=E,
        native_patterns=(
            # Assignments nest under a reservation, so the reservations pattern covers them.
            "/v1/projects/*/locations/*/reservations",
            "/v1/projects/*/locations/*/capacityCommitments",
            "/v1/projects/*/locations/*:searchAllAssignments",
        ),
        terraform_endpoint="bigquery_reservation_custom_endpoint",
        gcloud_override="bigqueryreservation",
    ),
    _svc(
        "biglake",
        "Lakehouse for Apache Iceberg",
        category="Data analytics",
        availability=E,
        native_patterns=("/v1/projects/*/locations/*/catalogs",),
        terraform_endpoint="biglake_custom_endpoint",
        gcloud_override="biglake",
    ),
    _svc(
        "composer",
        "Managed Service for Apache Airflow",
        category="Data analytics",
        availability=E,
        native_patterns=("/v1/projects/*/locations/*/environments",),
        terraform_endpoint="composer_custom_endpoint",
        gcloud_override="composer",
    ),
    # --- Observability ------------------------------------------------------------------
    _svc(
        "logging",
        "Cloud Logging",
        versions=("v2",),
        category="Observability and monitoring",
        availability=E,
        unambiguous_native_prefixes=("/v2/entries",),
        terraform_endpoint="logging_custom_endpoint",
        gcloud_override="logging",
    ),
    _svc(
        "monitoring",
        "Cloud Monitoring",
        versions=("v3",),
        category="Observability and monitoring",
        availability=E,
        terraform_endpoint="monitoring_custom_endpoint",
        gcloud_override="monitoring",
    ),
    # --- Compute and containers ---------------------------------------------------------
    _svc(
        "compute",
        "Compute Engine",
        native_root="/compute",
        category="Compute",
        availability=E,
        unambiguous_native_prefixes=("/compute/v1",),
        terraform_endpoint="compute_custom_endpoint",
        gcloud_override="compute",
    ),
    _svc(
        "container",
        "Google Kubernetes Engine",
        category="Compute",
        availability=E,
        native_patterns=(
            "/v1/projects/*/locations/*/clusters",
            "/v1/projects/*/locations/*/operations",
            "/v1/projects/*/locations/*/serverConfig",
        ),
        terraform_endpoint="container_custom_endpoint",
        terraform_endpoint_has_version=False,
        gcloud_override="container",
    ),
    _svc(
        "run",
        "Cloud Run",
        versions=("v2",),
        category="Compute",
        availability=E,
        native_patterns=(
            "/v2/projects/*/locations/*/services",
            "/v2/projects/*/locations/*/jobs",
        ),
        terraform_endpoint="cloud_run_v2_custom_endpoint",
        gcloud_override="run",
    ),
    # --- Databases ----------------------------------------------------------------------
    _svc(
        "sqladmin",
        "Cloud SQL",
        native_root="/sql",
        versions=("v1beta4",),
        category="Databases",
        availability=E,
        unambiguous_native_prefixes=("/sql/v1beta4",),
        terraform_endpoint="sql_custom_endpoint",
        # The provider's Cloud SQL client is handwritten and appends ``sql/v1beta4/`` to this
        # endpoint itself, unlike the generated clients that expect the version in it.
        terraform_endpoint_has_version=False,
        gcloud_override="sqladmin",
    ),
    # --- Development and deployment -----------------------------------------------------
    _svc(
        "artifactregistry",
        "Artifact Registry",
        category="Development and deployment",
        availability=E,
        native_patterns=("/v1/projects/*/locations/*/repositories",),
        terraform_endpoint="artifact_registry_custom_endpoint",
        gcloud_override="artifactregistry",
    ),
    # --- Security -----------------------------------------------------------------------
    _svc(
        "cloudkms",
        "Cloud Key Management Service",
        category="Security",
        availability=E,
        native_patterns=("/v1/projects/*/locations/*/keyRings",),
        terraform_endpoint="kms_custom_endpoint",
        gcloud_override="cloudkms",
    ),
    _svc(
        "secretmanager",
        "Secret Manager",
        category="Security",
        availability=E,
        native_patterns=("/v1/projects/*/secrets", "/v1/projects/*/locations/*/secrets"),
        terraform_endpoint="secret_manager_custom_endpoint",
        # S3NS has no regional endpoints: regional secrets go through the global API, and the
        # provider's default regional host (secretmanager.<region>.rep...) does not exist.
        terraform_endpoint_aliases=("secret_manager_regional_custom_endpoint",),
        gcloud_override="secretmanager",
    ),
    # --- Networking ---------------------------------------------------------------------
    _svc(
        "dns",
        "Cloud DNS",
        native_root="/dns",
        category="Networking",
        availability=E,
        unambiguous_native_prefixes=("/dns/v1",),
        terraform_endpoint="dns_custom_endpoint",
        gcloud_override="dns",
    ),
    _svc(
        "servicedirectory",
        "Service Directory",
        category="Networking",
        availability=E,
        native_patterns=("/v1/projects/*/locations/*/namespaces",),
        # No terraform_endpoint: Service Directory resources exist only in the google-beta
        # provider, which has no matching argument in the GA one. Generating it anyway made
        # every configuration fail with "an argument named ... is not expected here".
        gcloud_override="servicedirectory",
    ),
    # --- Catalogued, not yet emulated ---------------------------------------------------
    # On the S3NS products list since the 2026-10 refresh. Listing them stops the `catalog`
    # rule from calling them unavailable; until their use cases exist, calls answer 501. No
    # Terraform or gcloud endpoint is generated for them, because nothing would answer it.
    # S3NS offers no Terraform for Bigtable, and has published no differences page for the
    # other two, so there is no rule set to emulate yet.
    _svc("bigtableadmin", "Bigtable", versions=("v2",), category="Databases"),
    _svc("aiplatform", "Gemini Enterprise Agent Platform", category="AI and machine learning"),
    _svc("dataproc", "Managed Service for Apache Spark", category="Data analytics"),
)

PRODUCTS: tuple[Product, ...] = (
    # Compute Engine is one API and eleven catalogued products. Terraform's
    # google_compute_security_policy, _region_backend_service and _router all send traffic to
    # compute/v1, so serving them anywhere else would emulate a path nothing calls.
    Product("Hyperdisk", "Compute", "compute"),
    Product("Cloud GPUs", "Compute", "compute"),
    Product("Shielded VM", "Compute", "compute"),
    Product("Container-Optimized OS", "Compute", "compute"),
    Product("Virtual Private Cloud", "Networking", "compute"),
    Product("Cloud Load Balancing", "Networking", "compute"),
    Product("Google Cloud Armor", "Networking", "compute"),
    Product("Cloud Next Generation Firewall", "Networking", "compute"),
    Product("Cloud NAT", "Networking", "compute"),
    Product("Cloud Router", "Networking", "compute"),
    Product("Cloud VPN", "Networking", "compute"),
    Product("Cloud Interconnect", "Networking", "compute"),
    Product("Network Service Tiers", "Networking", "compute"),
    Product("Private Service Connect", "Networking", "compute"),
    Product("VPC Service Controls", "Networking", "accesscontextmanager"),
    Product("Cloud Audit Logs", "Observability and monitoring", "logging"),
    Product("Workforce Identity Federation", "Access and resource management", "sts"),
    Product("Workload Identity Federation", "Access and resource management", "sts"),
    # No API surface at all: client-side tooling that talks to the APIs above.
    Product("Cloud Code", "Development and deployment", None),
    Product("Cloud Code for IntelliJ", "Development and deployment", None),
    Product("Cloud Code for VS Code", "Development and deployment", None),
)

BY_KEY: dict[str, ServiceDescriptor] = {service.key: service for service in CATALOG}


def get(key: str) -> ServiceDescriptor | None:
    return BY_KEY.get(key)


def emulated() -> tuple[ServiceDescriptor, ...]:
    return tuple(service for service in CATALOG if service.is_emulated)


def products_served_by(key: str) -> tuple[Product, ...]:
    """Catalogued products that ``key``'s API serves besides its own."""
    return tuple(product for product in PRODUCTS if product.served_by == key)


def by_service_name(name: str, universe: Universe = S3NS) -> ServiceDescriptor | None:
    """Resolve ``storage.s3nsapis.fr`` (as used by Service Usage) to its descriptor."""
    for service in CATALOG:
        if service.service_name(universe) == name:
            return service
    return None


def resolve_host(host: str, universe: Universe = S3NS) -> ServiceDescriptor | None:
    """Resolve a request ``Host`` header in transparent mode.

    ``storage.s3nsapis.fr`` and ``storage-download.s3nsapis.fr`` both map to storage.
    """
    hostname = host.split(":", 1)[0].lower()
    suffix = f".{universe.api_domain}"
    if not hostname.endswith(suffix):
        return None
    label = hostname[: -len(suffix)].split("-", 1)[0]
    return next((s for s in CATALOG if s.host_prefix == label), None)


def _matches(path: str, prefix: str) -> bool:
    """Prefix match that also accepts a ``:customMethod`` suffix.

    Google's custom methods hang off the resource path with a colon (``/v2/entries:write``),
    so a prefix of ``/v2/entries`` has to match them or the route is unreachable.
    """
    return path == prefix or path.startswith(f"{prefix}/") or path.startswith(f"{prefix}:")


def resolve_path(path: str) -> tuple[ServiceDescriptor, str] | None:
    """Resolve a path in endpoint-override mode, returning the service and its native path.

    Synthetic roots win over native prefixes so that an explicit ``/storage/...`` from the
    generated configuration always beats a coincidental match.
    """
    for service in CATALOG:
        if _matches(path, service.synthetic_root):
            return service, service.to_native(path)
    for service in CATALOG:
        for prefix in service.unambiguous_native_prefixes:
            if _matches(path, prefix):
                return service, path
    for service in CATALOG:
        for pattern in service.native_patterns:
            if _compile_pattern(pattern).match(path):
                return service, path
    return None


@lru_cache(maxsize=None)
def _compile_pattern(pattern: str) -> re.Pattern[str]:
    """``/v1/projects/*/locations/*`` -> a regex whose ``*`` stops at a path separator."""
    body = "".join(
        "[^/]+" if part == "*" else re.escape(part) for part in re.split(r"(\*)", pattern)
    )
    return re.compile(f"^{body}(/.*)?$")
