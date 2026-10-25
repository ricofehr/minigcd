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

GLOBAL_LOCATION = "global"
"""Accepted by Cloud KMS and Artifact Registry, and it contains only ``u-france-east1``."""

KMS_PROTECTION_LEVEL = "SOFTWARE"
"""Cloud HSM and EKM are both absent, which leaves exactly one protection level."""

SQL_DATABASE_ENGINES = ("MYSQL", "POSTGRES")
"""Cloud SQL for SQL Server is not offered. The tier and storage tables live in
:mod:`minis3ns.domain.machines`, beside the Compute Engine hardware they mirror."""

SQL_EDITION = "ENTERPRISE_PLUS"

_ALL_ARTIFACT_MODES = frozenset({"STANDARD_REPOSITORY", "REMOTE_REPOSITORY", "VIRTUAL_REPOSITORY"})
ARTIFACT_MODES: dict[str, frozenset[str]] = {
    "DOCKER": _ALL_ARTIFACT_MODES,
    "NPM": _ALL_ARTIFACT_MODES,
    "APT": frozenset({"STANDARD_REPOSITORY"}),
    "YUM": frozenset({"STANDARD_REPOSITORY"}),
}
"""The format and mode matrix of the Artifact Registry differences page: four formats, and
remote and virtual repositories for Docker and NPM only."""

NETWORK_TIER = "PREMIUM"
"""Standard Tier is not offered, so every address and forwarding rule is Premium."""

INTERCONNECT_TYPES = frozenset({"DEDICATED", "PARTNER"})
"""Dedicated and Partner Interconnect; Cross-Cloud Interconnect is not offered.

The load-balancing differences page still says Partner Interconnect is unavailable. The
Interconnect page is the product's own, so it wins over that stale mention:
- https://documentation.s3ns.fr/network-connectivity/docs/interconnect/tpc-differences
- https://documentation.s3ns.fr/load-balancing/docs/tpc-differences
"""

INTERCONNECT_DOCUMENTATION = (
    "https://documentation.s3ns.fr/network-connectivity/docs/interconnect/tpc-differences"
)

WORKFORCE_POSIX_ATTRIBUTE = "google.posix_username"
"""Optional on Google Cloud, required by S3NS on every workforce provider, or SSH breaks.
https://documentation.s3ns.fr/docs/get-started-tpc/set-up-identity-provider"""

VPC_SC_SUPPORTED_SERVICE_KEYS = frozenset(
    {
        "accessapproval",
        "artifactregistry",
        "bigquery",
        "bigqueryreservation",
        "cloudkms",
        "cloudresourcemanager",
        "compute",
        "container",
        "dns",
        "essentialcontacts",
        "iam",
        "iamcredentials",
        "logging",
        "monitoring",
        "orgpolicy",
        "pubsub",
        "servicedirectory",
        "sqladmin",
        "storage",
        "sts",
    }
)
"""The twenty APIs a service perimeter can restrict, per the VPC-SC differences page.

Catalog keys rather than endpoints, so the check still holds if the universe changes: the
endpoint is derived from :class:`~minis3ns.domain.universe.Universe` where it is used.
"""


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
                "not compatible with Arm; use a C4, C3 or M3 machine type.",
            )
            return
        self._violation(
            "machine-type",
            f"Machine type {name!r} is not available in Cloud de Confiance. Available series: "
            f"{', '.join(series.upper() for series in machines.AVAILABLE_SERIES)}. If you need "
            "small machine types such as N2, S3NS recommends C3 or C4.",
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
        """GPUs exist only as H100s welded to the Edge A3 and A3 High machine types."""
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
                f"({machines.EDGE_A3.name!r}) and the A3 High machine types "
                f"({', '.join(repr(machine.name) for machine in machines.A3_HIGH)}), not with "
                f"{machine_type_name!r}.",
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
        """Spot VMs exist on every series; preemptible VMs, their legacy form, do not.

        ``preemptible: true`` alongside ``provisioningModel: SPOT`` is still a Spot VM —
        Google's own Terraform sample for Spot sets both — so only a bare preemptible request
        is refused.
        """
        spot = str(scheduling.get("provisioningModel") or "").upper() == "SPOT"
        if scheduling.get("preemptible") and not spot:
            self._violation(
                "cost-optimization",
                "Preemptible VMs are not available in Cloud de Confiance. Spot VMs, their "
                "successor, are: set 'provisioningModel' to SPOT instead.",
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

    # --- Identity federation ------------------------------------------------------------

    def check_workforce_attribute_mapping(self, mapping: dict) -> None:
        """Cloud de Confiance requires ``google.posix_username`` on a workforce provider.

        Valid on Google Cloud, broken here: without it a federated user cannot SSH to a VM,
        and the failure surfaces long after the pool was configured.
        """
        if WORKFORCE_POSIX_ATTRIBUTE in mapping:
            return
        self._violation(
            "federation-posix-username",
            f"A workforce pool provider must map {WORKFORCE_POSIX_ATTRIBUTE!r} in Cloud de "
            "Confiance; the mapping is optional on Google Cloud but required here for SSH to "
            "work. Add it to 'attributeMapping', for example "
            f"{WORKFORCE_POSIX_ATTRIBUTE!r}: \"assertion.subject.split('@')[0]\".",
        )

    # --- Cloud KMS ----------------------------------------------------------------------

    def check_kms_location(self, location: str | None) -> None:
        """Like :meth:`check_location`, but ``global`` is legal and means ``u-france-east1``."""
        if location and location.strip().lower() == GLOBAL_LOCATION:
            return
        self.check_location(location)

    def check_protection_level(self, level: str | None) -> None:
        """Cloud HSM and EKM over internet are both absent, leaving software keys only."""
        if not level or str(level).upper() == KMS_PROTECTION_LEVEL:
            return
        self._violation(
            "kms-protection-level",
            f"Protection level {level!r} is not available in Cloud de Confiance. Cloud HSM and "
            f"external key management are not offered; use {KMS_PROTECTION_LEVEL!r}.",
        )

    def check_random_bytes(self) -> None:
        self._violation(
            "kms-protection-level",
            "'generateRandomBytes' is not supported in Cloud de Confiance; it requires a "
            "Cloud HSM, and no HSM protection level is offered.",
        )

    # --- Cloud SQL ----------------------------------------------------------------------

    def check_database_version(self, version: str | None) -> None:
        if not version:
            return
        engine = str(version).upper().split("_", 1)[0]
        if engine in SQL_DATABASE_ENGINES:
            return
        self._violation(
            "sql-engine",
            f"Database version {version!r} is not available in Cloud de Confiance. Cloud SQL "
            f"for SQL Server is not offered; use MySQL or PostgreSQL.",
        )

    def check_sql_edition(self, edition: str | None) -> None:
        if not edition or str(edition).upper() == SQL_EDITION:
            return
        self._violation(
            "sql-edition",
            f"Cloud SQL edition {edition!r} is not available in Cloud de Confiance. Only "
            f"{SQL_EDITION!r} is offered.",
        )

    def check_sql_tier(self, tier: str | None) -> None:
        if not tier or tier in machines.SQL_TIERS:
            return
        self._violation(
            "sql-tier",
            f"Cloud SQL tier {tier!r} is not available in Cloud de Confiance. Only the "
            f"performance-optimized C3 tiers are offered: {', '.join(machines.SQL_TIERS)}.",
        )

    def check_sql_storage(self, storage_type: str | None) -> None:
        if not storage_type or str(storage_type).upper() in machines.SQL_STORAGE_TYPES:
            return
        self._violation(
            "sql-storage",
            f"Cloud SQL storage type {storage_type!r} is not available in Cloud de Confiance. "
            "Hyperdisk Balanced and Hyperdisk Balanced High Availability are the only options; "
            "PD_SSD and PD_HDD do not exist.",
        )

    def check_sql_iam_user_type(self, user_type: str | None) -> None:
        """IAM database authentication covers service accounts only, not humans or groups."""
        if not user_type or str(user_type).upper() not in ("CLOUD_IAM_USER", "CLOUD_IAM_GROUP"):
            return
        self._violation(
            "sql-iam-auth",
            f"Cloud SQL user type {user_type!r} is not available in Cloud de Confiance. IAM "
            "database authentication is limited to service accounts, so use "
            "'CLOUD_IAM_SERVICE_ACCOUNT'.",
        )

    def check_sql_data_cache(self, enabled: bool) -> None:
        if not enabled:
            return
        self._violation(
            "sql-data-cache",
            "The Cloud SQL data cache is not available in Cloud de Confiance.",
        )

    # Private connectivity for Cloud SQL is Private Service Connect, and only that. This is
    # the S3NS restriction most likely to be missed, because the configuration every Google
    # Cloud tutorial writes — a private IP peered through private services access — is
    # accepted by the API surface right up to the point where the peering turns out not to
    # exist. Four checks share the rule id, as the two Cloud KMS ones do.

    def check_sql_private_network(self, network: str | None) -> None:
        if not network:
            return
        self._violation(
            "sql-networking",
            "Private services access is not available in Cloud de Confiance, so "
            "'ipConfiguration.privateNetwork' cannot be used. Reach a private instance over "
            "Private Service Connect instead: set 'ipConfiguration.pscConfig' with "
            "'pscEnabled: true', leave 'ipv4Enabled' false, and create the endpoint in the "
            "consumer project.",
        )

    def check_sql_allocated_ip_range(self, allocated_range: str | None) -> None:
        """The range reserved for the peering, so it has nothing to name here."""
        if not allocated_range:
            return
        self._violation(
            "sql-networking",
            "'ipConfiguration.allocatedIpRange' only applies to private services access, "
            "which is not available in Cloud de Confiance. Private Service Connect needs no "
            "reserved range; remove it and use 'ipConfiguration.pscConfig'.",
        )

    def check_sql_private_path(self, enabled: bool) -> None:
        if not enabled:
            return
        self._violation(
            "sql-networking",
            "Private path for Google Cloud services rides on private services access, which "
            "is not available in Cloud de Confiance. Other services reach this instance "
            "through a Private Service Connect endpoint like any other consumer.",
        )

    def check_psc_automation(self, connections: list | None) -> None:
        if not connections:
            return
        self._violation(
            "sql-networking",
            "Private Service Connect with service automation is not available in Cloud de "
            "Confiance; create the endpoint in the consumer project yourself, targeting the "
            "instance's 'pscServiceAttachmentLink'.",
        )

    def check_psc_public_ip(self, psc_enabled: bool, ipv4_enabled: bool) -> None:
        """A public IP defeats the point, and Cloud SQL refuses the combination anyway.

        Worth its own check because it is where the fix for the rule above goes wrong: drop
        ``privateNetwork``, add ``pscConfig``, and the instance keeps the public IP that
        ``ipv4Enabled`` defaults to — reading as private while being reachable from anywhere.
        """
        if not (psc_enabled and ipv4_enabled):
            return
        self._violation(
            "sql-networking",
            "A Private Service Connect instance cannot also have a public IP. Set "
            "'ipConfiguration.ipv4Enabled' to false.",
        )

    # --- Artifact Registry --------------------------------------------------------------

    def check_repository_format(self, repository_format: str | None) -> None:
        if not repository_format or str(repository_format).upper() in ARTIFACT_MODES:
            return
        self._violation(
            "artifact-format",
            f"Repository format {repository_format!r} is not available in Cloud de Confiance. "
            f"Only {', '.join(sorted(ARTIFACT_MODES))} repositories are offered.",
        )

    def check_repository_mode(self, repository_format: str, mode: str | None) -> None:
        """Only for a format S3NS offers; an unknown format is ``artifact-format``'s to report."""
        allowed = ARTIFACT_MODES.get(str(repository_format).upper())
        if allowed is None or not mode or str(mode).upper() in allowed:
            return
        self._violation(
            "artifact-mode",
            f"Repository mode {mode!r} is not available for {repository_format} repositories in "
            f"Cloud de Confiance; use {', '.join(sorted(allowed))}. Remote and virtual "
            "repositories exist for Docker and NPM only.",
        )

    def check_cleanup_policies(self, policies: dict | list | None) -> None:
        if not policies:
            return
        self._violation(
            "artifact-cleanup",
            "Artifact Registry cleanup policies are not available in Cloud de Confiance.",
        )

    # --- Cloud DNS ----------------------------------------------------------------------

    def check_zone_visibility(self, visibility: str | None) -> None:
        """Only private zones exist; a public zone would need public DNS resolution."""
        if not visibility or str(visibility).lower() == "private":
            return
        self._violation(
            "dns-visibility",
            f"DNS zone visibility {visibility!r} is not available in Cloud de Confiance. Only "
            "private zones are offered; public DNS zones are not supported.",
        )

    # --- Cloud Load Balancing, Cloud Armor and Cloud NGFW -------------------------------

    def check_regional_scope(self, kind: str, scope: str) -> None:
        """Cloud de Confiance is one region, so every load balancer resource is regional."""
        if scope == "region":
            return
        self._violation(
            "load-balancer-scope",
            f"Global {kind} are not available in Cloud de Confiance. Only regional load "
            f"balancers exist, so use the regional {kind} in {self.universe.region!r}.",
        )

    def check_network_tier(self, tier: str | None) -> None:
        if not tier or str(tier).upper() == NETWORK_TIER:
            return
        self._violation(
            "network-tier",
            f"Network Service Tier {tier!r} is not available in Cloud de Confiance. Only "
            f"{NETWORK_TIER} Tier is offered.",
        )

    def check_backend(self, backend: dict) -> None:
        """A backend bucket has no equivalent: Cloud CDN and backend buckets are both absent."""
        if "/backendBuckets/" in str(backend.get("group") or ""):
            self._violation(
                "backend-type",
                "Backend buckets referencing Cloud Storage are not available in Cloud de "
                "Confiance; back the load balancer with an instance group instead.",
            )

    def check_backend_service_payload(self, payload: dict) -> None:
        if payload.get("bucketName") or payload.get("cdnPolicy") or payload.get("enableCDN"):
            self._violation(
                "backend-type",
                "Cloud CDN and backend buckets are not available in Cloud de Confiance.",
            )
        for backend in payload.get("backends") or []:
            if isinstance(backend, dict):
                self.check_backend(backend)

    def check_managed_certificate(self, certificate: dict) -> None:
        if certificate.get("managed") or str(certificate.get("type") or "").upper() == "MANAGED":
            self._violation(
                "certificate-manager",
                "Google-managed SSL certificates and Certificate Manager are not available in "
                "Cloud de Confiance; upload a self-managed certificate instead.",
            )

    def check_security_policy(self, policy: dict) -> None:
        """Cloud Armor Enterprise does not exist here, and neither do edge policies."""
        policy_type = str(policy.get("type") or "").upper()
        if policy_type and policy_type != "CLOUD_ARMOR":
            self._violation(
                "armor-tier",
                f"Security policy type {policy_type!r} is not available in Cloud de Confiance. "
                "Only regional external Application Load Balancer policies ('CLOUD_ARMOR') are "
                "offered; edge and network-edge policies are not.",
            )
        # Only when it is actually turned on: the Terraform provider emits the block with
        # ``enable = false`` in configurations that do not use Adaptive Protection at all, and
        # refusing those would be a false positive on a perfectly valid S3NS deployment.
        defense = (policy.get("adaptiveProtectionConfig") or {}).get("layer7DdosDefenseConfig")
        if isinstance(defense, dict) and defense.get("enable"):
            self._violation(
                "armor-tier",
                "Adaptive Protection requires Cloud Armor Enterprise, which is not available "
                "in Cloud de Confiance.",
            )
        for rule in policy.get("rules") or []:
            if isinstance(rule, dict):
                self.check_security_policy_rule(rule)

    def check_security_policy_rule(self, rule: dict) -> None:
        action = str(rule.get("action") or "").lower()
        if "recaptcha" in action or "redirect" in action:
            self._violation(
                "armor-tier",
                f"Security policy action {rule.get('action')!r} needs reCAPTCHA, which is not "
                "available in Cloud de Confiance.",
            )
        if _mentions_bot(rule):
            self._violation(
                "armor-tier",
                "Bot management rules require Cloud Armor Enterprise, which is not available "
                "in Cloud de Confiance.",
            )

    def check_firewall_policy_rule(self, rule: dict) -> None:
        """Cloud NGFW Enterprise — the layer-7 tier — is not offered."""
        if rule.get("securityProfileGroup") or rule.get("tlsInspect"):
            self._violation(
                "ngfw-tier",
                "Security profile groups and TLS inspection require Cloud NGFW Enterprise, "
                "which is not available in Cloud de Confiance. Only the Essentials and "
                "Standard tiers are offered.",
            )

    # --- Hybrid connectivity ------------------------------------------------------------

    def check_interconnect_type(self, interconnect_type: str | None) -> None:
        if not interconnect_type or str(interconnect_type).upper() in INTERCONNECT_TYPES:
            return
        self._violation(
            "interconnect-type",
            f"Interconnect type {interconnect_type!r} is not available in Cloud de Confiance. "
            f"Only {' and '.join(sorted(INTERCONNECT_TYPES))} are offered; Cross-Cloud "
            f"Interconnect is not. See {INTERCONNECT_DOCUMENTATION}.",
        )

    def check_cross_cloud_interconnect(self, remote_location: str | None) -> None:
        """A ``remoteLocation`` is what makes an interconnect Cross-Cloud rather than Dedicated."""
        if not remote_location:
            return
        self._violation(
            "interconnect-type",
            f"Interconnect remote location {remote_location!r} would make this a Cross-Cloud "
            "Interconnect, which is not available in Cloud de Confiance. Use Dedicated or "
            f"Partner Interconnect. See {INTERCONNECT_DOCUMENTATION}.",
        )

    # --- VPC Service Controls -----------------------------------------------------------

    def check_access_level_scope(self, has_parent: bool) -> None:
        if has_parent:
            return
        self._violation(
            "vpc-sc-access-level",
            "Standalone access levels are not available in Cloud de Confiance; an access "
            "level has to belong to an access policy.",
        )

    def check_custom_access_level(self, level: dict) -> None:
        if not level.get("custom"):
            return
        self._violation(
            "vpc-sc-access-level",
            "Custom access levels are not available in Cloud de Confiance; use a basic access "
            "level with conditions instead.",
        )

    def check_perimeter_type(self, perimeter_type: str | None) -> None:
        if not perimeter_type or str(perimeter_type).upper() != "PERIMETER_TYPE_BRIDGE":
            return
        self._violation(
            "vpc-sc-bridge",
            "Service perimeter bridges are not available in Cloud de Confiance; use ingress "
            "and egress rules to allow traffic between perimeters.",
        )

    def check_perimeter_services(self, services: list) -> None:
        supported = {self.universe.endpoint(key) for key in VPC_SC_SUPPORTED_SERVICE_KEYS}
        for service in services:
            if service in ("*", "RESTRICTED-SERVICES") or service in supported:
                continue
            self._violation(
                "vpc-sc-service",
                f"Service {service!r} cannot be restricted by a perimeter in Cloud de "
                "Confiance; only the twenty supported APIs can. See "
                "https://documentation.s3ns.fr/vpc-service-controls/docs/tpc-differences.",
            )

    def check_perimeter_rule(self, rule: dict) -> None:
        """Ingress and egress rules are far narrower here than on Google Cloud.

        The differences page rules out four things a rule can normally say: a service method,
        a service account or identity group, a third-party identity, and a VPC network.
        """
        for section in ("ingressFrom", "egressFrom", "ingressTo", "egressTo"):
            block = rule.get(section)
            if not isinstance(block, dict):
                continue
            if block.get("identityType") == "ANY_SERVICE_ACCOUNT" or any(
                str(identity).startswith(("serviceAccount:", "group:"))
                for identity in block.get("identities") or []
            ):
                self._violation(
                    "vpc-sc-rule",
                    "Service accounts and identity groups cannot be named in Cloud de "
                    "Confiance perimeter rules.",
                )
            for source in block.get("sources") or []:
                if isinstance(source, dict) and source.get("resource"):
                    self._violation(
                        "vpc-sc-rule",
                        "VPC networks cannot be named as sources in Cloud de Confiance "
                        "perimeter rules; use an access level instead.",
                    )
            for operation in block.get("operations") or []:
                if isinstance(operation, dict) and operation.get("methodSelectors"):
                    self._violation(
                        "vpc-sc-rule",
                        "Service methods cannot be named in Cloud de Confiance perimeter "
                        "rules; allow the whole service instead.",
                    )

    def _violation(self, rule: str, message: str) -> None:
        if self.mode is ParityMode.OFF:
            return
        if self.mode is ParityMode.WARN:
            logger.warning("parity[%s]: %s", rule, message)
            return
        raise S3nsUnsupported(message, rule=rule)


def _mentions_bot(rule: dict) -> bool:
    """Whether a preconfigured WAF rule pulls in a bot-management expression set.

    Bot management lives in the ``expr`` rather than a dedicated field, so there is nothing
    more structural to match on than the rule set name Google gives it.
    """
    match = rule.get("match")
    if not isinstance(match, dict):
        return False
    expression = (match.get("expr") or {}).get("expression", "")
    return "bot" in str(expression).lower()


def _short_name(value: str) -> str:
    """Accept either a bare name or a full resource URL; callers pass both.

    Compute Engine references resources as ``projects/p/zones/z/diskTypes/hyperdisk-balanced``
    just as often as ``hyperdisk-balanced``, and the rules care only about the last segment.
    """
    return value.rstrip("/").rsplit("/", 1)[-1]
