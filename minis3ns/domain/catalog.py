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
    """One S3NS product and everything the emulator needs to know about it."""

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
        """Rewrite a synthetic path into the native one, e.g. ``/pubsub/v1/x`` -> ``/v1/x``."""
        remainder = path[len(self.synthetic_root) :]
        return f"{self.native_root}{remainder}"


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
        terraform_endpoint="iam_custom_endpoint",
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
    ),
    _svc(
        "orgpolicy",
        "Organization Policy",
        versions=("v2",),
        category="Access and resource management",
    ),
    _svc("accessapproval", "Access Transparency", category="Access and resource management"),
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
    _svc("bigqueryreservation", "BigQuery Reservation", category="Data analytics"),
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
        "sqladmin",
        "Cloud SQL",
        native_root="/sql",
        versions=("v1beta4",),
        category="Databases",
        unambiguous_native_prefixes=("/sql/v1beta4",),
        terraform_endpoint="sql_custom_endpoint",
        gcloud_override="sqladmin",
    ),
    _svc(
        "artifactregistry",
        "Artifact Registry",
        category="Development and deployment",
        terraform_endpoint="artifact_registry_custom_endpoint",
        gcloud_override="artifactregistry",
    ),
    _svc(
        "cloudkms",
        "Cloud Key Management Service",
        category="Security",
        terraform_endpoint="kms_custom_endpoint",
        gcloud_override="cloudkms",
    ),
    # --- Networking ---------------------------------------------------------------------
    _svc(
        "dns",
        "Cloud DNS",
        native_root="/dns",
        category="Networking",
        unambiguous_native_prefixes=("/dns/v1",),
        terraform_endpoint="dns_custom_endpoint",
        gcloud_override="dns",
    ),
    _svc("networkservices", "Cloud Load Balancing", category="Networking"),
    _svc("networksecurity", "Cloud NGFW and Cloud Armor", category="Networking"),
    _svc("vpcaccess", "Virtual Private Cloud", category="Networking"),
    _svc("servicedirectory", "Service Directory", category="Networking"),
)

BY_KEY: dict[str, ServiceDescriptor] = {service.key: service for service in CATALOG}


def get(key: str) -> ServiceDescriptor | None:
    return BY_KEY.get(key)


def emulated() -> tuple[ServiceDescriptor, ...]:
    return tuple(service for service in CATALOG if service.is_emulated)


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
