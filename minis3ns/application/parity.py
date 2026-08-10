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

from ..domain import catalog, machines
from ..domain.errors import S3nsUnsupported
from ..domain.universe import S3NS, Universe, has_project_prefix

logger = logging.getLogger("minis3ns.parity")

MULTI_REGION_LOCATIONS = frozenset(
    {"us", "eu", "asia", "global", "nam4", "eur4", "asia1", "nam-eur-asia1"}
)

GKE_RELEASE_CHANNELS = frozenset({"STABLE", "REGULAR"})
"""Cloud de Confiance offers neither the Rapid channel nor an unspecified one."""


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

    # --- Compute Engine and GKE ---------------------------------------------------------
    # S3NS documents these on the per-product difference pages. They are the rules most
    # likely to fire, because Terraform copied from a Google Cloud tutorial almost never
    # names a machine type or disk type that Cloud de Confiance actually offers.

    def check_machine_type(self, name: str) -> None:
        if machines.machine_type(name) is not None:
            return
        if machines.is_arm(name):
            self._violation(
                "architecture",
                f"Machine type {name!r} is Arm-based. Compute Engine in Cloud de Confiance is "
                "not compatible with Arm; use a C3 or M3 machine type.",
            )
            return
        self._violation(
            "machine-type",
            f"Machine type {name!r} is not available in Cloud de Confiance. Available series: "
            f"{', '.join(series.upper() for series in machines.AVAILABLE_SERIES)}. If you need "
            "small machine types such as N2, S3NS recommends C3.",
        )

    def check_disk_type(self, name: str) -> None:
        if machines.disk_type(_short_name(name)) is not None:
            return
        self._violation(
            "disk-type",
            f"Disk type {_short_name(name)!r} is not available in Cloud de Confiance. "
            f"{machines.HYPERDISK_BALANCED.name!r} is the only block storage type; if you use "
            "balanced persistent disk on Google Cloud, migrate to Hyperdisk.",
        )

    def check_accelerator(self, accelerator: str, machine_type_name: str) -> None:
        """GPUs exist only as the eight H100s welded to the single Edge A3 machine type."""
        short = _short_name(accelerator)
        if machines.accelerator_type(short) is None:
            self._violation(
                "accelerator",
                f"Accelerator {short!r} is not available in Cloud de Confiance. Only "
                f"{machines.H100.name!r} is offered, and TPUs are not available.",
            )
            return
        machine = machines.machine_type(machine_type_name)
        if machine is None or not machine.supports_accelerators:
            self._violation(
                "accelerator",
                f"{machines.H100.description} is only available with the Edge A3 machine type "
                f"({machines.EDGE_A3.name!r}), not with {machine_type_name!r}.",
            )

    def check_image_architecture(self, architecture: str | None) -> None:
        if not architecture or str(architecture).upper() != machines.ARCHITECTURE_ARM:
            return
        self._violation(
            "architecture",
            "Arm image families are not available in Cloud de Confiance; Compute Engine is "
            "not compatible with Arm-based images.",
        )

    def check_scheduling(self, scheduling: dict) -> None:
        """ "No cost-saving features are available in Cloud de Confiance." """
        model = str(scheduling.get("provisioningModel") or "").upper()
        if model == "SPOT" or scheduling.get("preemptible"):
            self._violation(
                "cost-optimization",
                "Spot and preemptible VMs are not available in Cloud de Confiance; no "
                "cost-saving provisioning models are offered. Use STANDARD provisioning.",
            )

    def check_confidential(self, config: dict) -> None:
        if config.get("enableConfidentialCompute"):
            self._violation(
                "confidential",
                "Confidential VM instances are not available in Cloud de Confiance. Shielded "
                "VM is available and is the supported hardening option.",
            )

    def check_network_exists(self, exists: bool, network: str) -> None:
        """Cloud de Confiance creates no default network, unlike a fresh Google Cloud project."""
        if exists:
            return
        if _short_name(network) == "default":
            self._violation(
                "default-network",
                "No default network is created in Cloud de Confiance. Create a VPC network "
                "explicitly before referring to it.",
            )
            return
        self._violation(
            "default-network",
            f"Network {_short_name(network)!r} does not exist. Cloud de Confiance creates no "
            "default network, so every VPC has to be created explicitly.",
        )

    def check_cluster_mode(self, autopilot_enabled: bool) -> None:
        if autopilot_enabled:
            return
        self._violation(
            "cluster-mode",
            "Only Autopilot clusters are available in Cloud de Confiance; GKE Standard "
            "clusters are not. Set autopilot.enabled to true.",
        )

    def check_vpc_native(self, vpc_native: bool) -> None:
        """Route-based clusters are a separate restriction from the Autopilot one.

        Reusing the cluster-mode rule told users to set ``autopilot.enabled`` when it was
        already true, which is worse than no message at all.
        """
        if vpc_native:
            return
        self._violation(
            "vpc-native",
            "Only VPC-native clusters are available in Cloud de Confiance; route-based "
            "clusters are not. Remove 'useIpAliases: false' from ipAllocationPolicy.",
        )

    def check_release_channel(self, channel: str | None) -> None:
        if not channel or str(channel).upper() in GKE_RELEASE_CHANNELS:
            return
        self._violation(
            "release-channel",
            f"GKE release channel {channel!r} is not available in Cloud de Confiance. Only "
            f"{' and '.join(sorted(GKE_RELEASE_CHANNELS))} are offered.",
        )

    def _violation(self, rule: str, message: str) -> None:
        if self.mode is ParityMode.OFF:
            return
        if self.mode is ParityMode.WARN:
            logger.warning("parity[%s]: %s", rule, message)
            return
        raise S3nsUnsupported(message, rule=rule)


def _short_name(value: str) -> str:
    """Accept either a bare name or a full resource URL; callers pass both.

    Compute Engine references resources as ``projects/p/zones/z/diskTypes/hyperdisk-balanced``
    just as often as ``hyperdisk-balanced``, and the rules care only about the last segment.
    """
    return value.rstrip("/").rsplit("/", 1)[-1]
