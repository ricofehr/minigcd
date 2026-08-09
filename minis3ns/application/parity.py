"""S3NS parity guardrails.

These are the reason minis3ns exists rather than a generic GCP emulator: code that works
against ``googleapis.com`` can still fail on Cloud de Confiance, and the failure normally
shows up at deploy time. Every rule here reproduces a documented S3NS restriction.

Set ``MINIS3NS_PARITY=warn`` to collect violations without failing, or ``off`` to disable.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import Enum

from ..domain import catalog
from ..domain.errors import S3nsUnsupported
from ..domain.universe import S3NS, Universe, has_project_prefix

logger = logging.getLogger("minis3ns.parity")

MULTI_REGION_LOCATIONS = frozenset(
    {"us", "eu", "asia", "global", "nam4", "eur4", "asia1", "nam-eur-asia1"}
)


class ParityMode(Enum):
    STRICT = "strict"
    WARN = "warn"
    OFF = "off"

    @classmethod
    def parse(cls, raw: str | None) -> ParityMode:
        if not raw:
            return cls.STRICT
        try:
            return cls(raw.strip().lower())
        except ValueError:
            return cls.STRICT


@dataclass(frozen=True)
class ParityRules:
    """Evaluates S3NS restrictions before a mutation is applied."""

    mode: ParityMode = ParityMode.STRICT
    universe: Universe = S3NS

    def check_location(self, location: str | None) -> None:
        """S3NS is a single region with three zones — multi-region storage does not exist."""
        if not location:
            return
        normalized = location.strip().lower()
        if self.universe.is_known_location(normalized):
            return
        if normalized in MULTI_REGION_LOCATIONS:
            self._violation(
                "single-region",
                f"Location {location!r} is a Google Cloud multi-region. Cloud de Confiance has "
                f"no inter-region redundancy; use {self.universe.region!r}.",
            )
            return
        self._violation(
            "single-region",
            f"Location {location!r} does not exist in Cloud de Confiance. Available locations: "
            f"{self.universe.region} and zones {', '.join(self.universe.zone_names)}.",
        )

    def check_project_id(self, project_id: str) -> None:
        """Project ids in the S3NS universe carry the ``s3ns:`` prefix."""
        if has_project_prefix(project_id):
            return
        self._violation(
            "project-prefix",
            f"Project id {project_id!r} is missing the universe prefix. Cloud de Confiance "
            f"project ids look like {self.universe.project_prefix}{project_id}.",
        )

    def check_service_available(self, service: catalog.ServiceDescriptor | None, name: str) -> None:
        """Reject products that Cloud de Confiance does not offer at all."""
        if service is not None:
            return
        self._violation(
            "catalog",
            f"{name!r} is not available in Cloud de Confiance. See "
            "https://documentation.s3ns.fr/products for the current catalog.",
        )

    def check_service_enabled(self, enabled: bool, service_name: str) -> None:
        """Real S3NS refuses calls to APIs that Service Usage has not enabled."""
        if enabled:
            return
        self._violation(
            "service-usage",
            f"Service {service_name!r} is not enabled for this project. Run "
            f"'gcloud services enable {service_name}' first.",
        )

    def _violation(self, rule: str, message: str) -> None:
        if self.mode is ParityMode.OFF:
            return
        if self.mode is ParityMode.WARN:
            logger.warning("parity[%s]: %s", rule, message)
            return
        raise S3nsUnsupported(message, rule=rule)
