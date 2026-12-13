"""The S3NS universe: the constants that make Cloud de Confiance a distinct GCP universe.

Sourced from https://documentation.s3ns.fr/docs/overview/tpc-key-differences.
"""

from __future__ import annotations

from dataclasses import dataclass, field

PROJECT_PREFIX = "s3ns:"


@dataclass(frozen=True)
class Universe:
    """Identity of a GCP universe. The default instance describes S3NS."""

    api_domain: str = "s3nsapis.fr"
    web_domain: str = "cloud.s3nscloud.fr"
    project_prefix: str = PROJECT_PREFIX
    service_account_domain: str = "s3ns.iam.gserviceaccount.com"
    region: str = "u-france-east1"
    zones: tuple[str, ...] = field(default_factory=lambda: ("a", "b", "c"))

    @property
    def zone_names(self) -> tuple[str, ...]:
        return tuple(f"{self.region}-{suffix}" for suffix in self.zones)

    def endpoint(self, api_host_prefix: str) -> str:
        """The production S3NS endpoint for a service, e.g. ``storage.s3nsapis.fr``."""
        return f"{api_host_prefix}.{self.api_domain}"

    def is_known_location(self, location: str) -> bool:
        """S3NS is a single region with three zones; nothing else is a valid location."""
        normalized = location.strip().lower()
        return normalized == self.region or normalized in self.zone_names

    def service_account_email(self, account_id: str, project_id: str) -> str:
        return f"{account_id}@{strip_project_prefix(project_id)}.{self.service_account_domain}"


S3NS = Universe()


def strip_project_prefix(project_id: str) -> str:
    """``s3ns:demo`` -> ``demo``. Used wherever a bare id is needed (SA emails, DuckDB schemas)."""
    prefix = PROJECT_PREFIX
    return project_id[len(prefix) :] if project_id.startswith(prefix) else project_id


def has_project_prefix(project_id: str) -> bool:
    return project_id.startswith(PROJECT_PREFIX)
