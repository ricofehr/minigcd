"""GKE (container v1) — Autopilot only, as Cloud de Confiance offers nothing else.

Autopilot removes most of the API surface: there are no node pools to create, resize or
upgrade, because the control plane owns the nodes. What remains is cluster lifecycle plus
operations.

Control-plane only: a cluster gets an endpoint, a CA certificate and a `RUNNING` status, but
there is no Kubernetes API behind it — ``kubectl`` will not talk to a cluster created here.
"""

from __future__ import annotations

import base64
from typing import Any

from ...domain import machines
from ...domain.errors import AlreadyExists, InvalidArgument, NotFound
from ...domain.names import validate_gce_name
from ...domain.operation import container_operation
from ...domain.universe import strip_project_prefix
from ..payload import as_dict, as_str
from .base import ServiceDeps

CLUSTERS = "gke_clusters"
OPERATIONS = "gke_operations"
COMPUTE_NETWORKS = "gce_networks"
"""GKE clusters live in a VPC, and that VPC is a Compute Engine resource."""

DEFAULT_CHANNEL = "REGULAR"
DEFAULT_CLUSTER_CIDR = "10.4.0.0/14"
DEFAULT_SERVICES_CIDR = "10.8.0.0/20"
MAX_PODS_PER_NODE = 32
"""Cloud de Confiance caps Autopilot pod density at 32 per node."""

GKE_DNS_SUFFIX = "u-france-east1.gke.goog"
"""Where the control plane's DNS endpoint lives."""

WORKLOAD_IDENTITY_SUFFIX = "s3ns.svc.id.goog"
"""S3NS uses its own workload identity domain, not ``svc.id.goog``."""

SUPPORTED_VERSIONS = ("1.32.4-gke.1000", "1.33.2-gke.1000", "1.34.1-gke.1000")
DEFAULT_VERSION = SUPPORTED_VERSIONS[-2]

CHANNEL_BY_NUMBER = {0: "UNSPECIFIED", 1: "RAPID", 2: "REGULAR", 3: "STABLE"}
"""``ReleaseChannel.Channel`` enum numbers.

The generated REST clients request ``$alt=json;enum-encoding=int``, so a channel arrives as
``2`` rather than ``"REGULAR"``. Proto3 JSON permits both, so the emulator has to as well.
"""


def normalise_channel(channel: Any) -> str | None:
    if channel is None or channel == "":
        return None
    if isinstance(channel, bool):
        return None
    if isinstance(channel, int):
        return CHANNEL_BY_NUMBER.get(channel, str(channel))
    return str(channel)


class ContainerService:
    """Use cases for container.s3nsapis.fr."""

    def __init__(self, deps: ServiceDeps):
        self.deps = deps

    def create_cluster(
        self, project_id: str, location: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self._require_region(location)
        requested = as_dict(payload, "cluster") or payload
        name = as_str(requested, "name")
        if not name:
            raise InvalidArgument("Field 'cluster.name' is required.")
        validate_gce_name("cluster", name)

        autopilot = as_dict(requested, "autopilot")
        self.deps.parity.check_cluster_mode(bool(autopilot.get("enabled")))
        channel = normalise_channel(as_dict(requested, "releaseChannel").get("channel"))
        self.deps.parity.check_release_channel(channel)
        self._check_vpc_native(requested)
        self._require_network(project_id, as_str(requested, "network", "default"))

        key = self._key(project_id, location, name)
        if self.deps.store.get(CLUSTERS, key) is not None:
            raise AlreadyExists(
                f"Already exists: projects/{project_id}/locations/{location}/clusters/{name}"
            )

        cluster = self._build_cluster(project_id, location, name, requested, channel)
        self.deps.store.put(CLUSTERS, key, cluster)
        return self._operation(project_id, location, "CREATE_CLUSTER", cluster["selfLink"])

    def get_cluster(self, project_id: str, location: str, name: str) -> dict[str, Any]:
        cluster = self.deps.store.get(CLUSTERS, self._key(project_id, location, name))
        if cluster is None:
            raise NotFound(f"Not found: projects/{project_id}/locations/{location}/clusters/{name}")
        return cluster

    def list_clusters(self, project_id: str, location: str) -> list[dict[str, Any]]:
        """``location`` may be ``-``, which means every location."""
        prefix = f"{project_id}/" if location == "-" else f"{project_id}/{location}/"
        return [cluster for _, cluster in self.deps.store.scan(CLUSTERS, prefix)]

    def update_cluster(
        self, project_id: str, location: str, name: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        cluster = self.get_cluster(project_id, location, name)
        update = as_dict(payload, "update")
        if "desiredReleaseChannel" in update:
            channel = normalise_channel(as_dict(update, "desiredReleaseChannel").get("channel"))
            self.deps.parity.check_release_channel(channel)
            cluster["releaseChannel"] = {"channel": channel}
        if "desiredMasterVersion" in update:
            cluster["currentMasterVersion"] = as_str(update, "desiredMasterVersion")
        self.deps.store.put(CLUSTERS, self._key(project_id, location, name), cluster)
        return self._operation(project_id, location, "UPDATE_CLUSTER", cluster["selfLink"])

    def set_resource_labels(
        self, project_id: str, location: str, name: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        cluster = self.get_cluster(project_id, location, name)
        cluster["resourceLabels"] = as_dict(payload, "resourceLabels")
        self.deps.store.put(CLUSTERS, self._key(project_id, location, name), cluster)
        return self._operation(project_id, location, "SET_LABELS", cluster["selfLink"])

    def delete_cluster(self, project_id: str, location: str, name: str) -> dict[str, Any]:
        cluster = self.get_cluster(project_id, location, name)
        self.deps.store.delete(CLUSTERS, self._key(project_id, location, name))
        return self._operation(project_id, location, "DELETE_CLUSTER", cluster["selfLink"])

    def get_operation(self, project_id: str, location: str, name: str) -> dict[str, Any]:
        operation = self.deps.store.get(OPERATIONS, self._key(project_id, location, name))
        if operation is None:
            raise NotFound(
                f"Not found: projects/{project_id}/locations/{location}/operations/{name}"
            )
        return operation

    def list_operations(self, project_id: str, location: str) -> list[dict[str, Any]]:
        prefix = f"{project_id}/" if location == "-" else f"{project_id}/{location}/"
        return [operation for _, operation in self.deps.store.scan(OPERATIONS, prefix)]

    def server_config(self, location: str) -> dict[str, Any]:
        """Advertises only what Cloud de Confiance offers: Stable and Regular."""
        self.deps.parity.check_location(location)
        return {
            "defaultClusterVersion": DEFAULT_VERSION,
            "validMasterVersions": list(reversed(SUPPORTED_VERSIONS)),
            "validNodeVersions": list(reversed(SUPPORTED_VERSIONS)),
            "defaultImageType": "COS_CONTAINERD",
            "validImageTypes": ["COS_CONTAINERD"],
            "channels": [
                {
                    "channel": "STABLE",
                    "defaultVersion": SUPPORTED_VERSIONS[0],
                    "validVersions": [SUPPORTED_VERSIONS[0]],
                },
                {
                    "channel": "REGULAR",
                    "defaultVersion": DEFAULT_VERSION,
                    "validVersions": list(SUPPORTED_VERSIONS[1:]),
                },
            ],
        }

    # --- helpers ------------------------------------------------------------------------
    def _require_region(self, location: str) -> None:
        """Autopilot clusters are regional; a zone is not a valid location."""
        self.deps.parity.check_location(location)
        if location != self.deps.universe.region:
            raise InvalidArgument(
                f"{location!r} is a zone. Autopilot clusters are regional; use "
                f"{self.deps.universe.region!r}."
            )

    def _require_network(self, project_id: str, network: str) -> None:
        """The same "no default network" rule the Compute path enforces.

        Skipping it here let a cluster referencing a nonexistent (or the absent ``default``)
        network succeed, which is the very failure the guardrail exists to surface.
        """
        exists = (
            self.deps.store.get(COMPUTE_NETWORKS, f"{project_id}/{_short(network)}") is not None
        )
        self.deps.parity.check_network_exists(exists, network)

    def _check_vpc_native(self, requested: dict[str, Any]) -> None:
        """Route-based clusters do not exist on S3NS; only VPC-native ones do."""
        policy = requested.get("ipAllocationPolicy")
        if isinstance(policy, dict) and policy.get("useIpAliases") is False:
            self.deps.parity.check_vpc_native(False)

    def _build_cluster(
        self,
        project_id: str,
        location: str,
        name: str,
        requested: dict[str, Any],
        channel: str | None,
    ) -> dict[str, Any]:
        endpoint = self._endpoint(f"{project_id}/{location}/{name}")
        now = self.deps.clock.now_rfc3339()
        # The provider sends the ipAllocationPolicy form; discarding it and echoing a
        # hardcoded range gave `terraform plan` permanent drift.
        policy = as_dict(requested, "ipAllocationPolicy")
        cluster_cidr = (
            as_str(policy, "clusterIpv4CidrBlock")
            or as_str(requested, "clusterIpv4Cidr")
            or DEFAULT_CLUSTER_CIDR
        )
        services_cidr = as_str(policy, "servicesIpv4CidrBlock") or DEFAULT_SERVICES_CIDR
        return {
            "name": name,
            "description": as_str(requested, "description"),
            "location": location,
            "locations": list(self.deps.universe.zone_names),
            "zone": location,
            "status": "RUNNING",
            "autopilot": {"enabled": True},
            "network": _short(as_str(requested, "network", "default")),
            "subnetwork": _short(as_str(requested, "subnetwork")),
            "clusterIpv4Cidr": cluster_cidr,
            "servicesIpv4Cidr": services_cidr,
            "endpoint": endpoint,
            "privateClusterConfig": _private_cluster_config(
                as_dict(requested, "privateClusterConfig"),
                as_dict(requested, "controlPlaneEndpointsConfig"),
                endpoint,
            ),
            "controlPlaneEndpointsConfig": _control_plane_endpoints(
                as_dict(requested, "controlPlaneEndpointsConfig"), endpoint
            ),
            "initialClusterVersion": as_str(requested, "initialClusterVersion", DEFAULT_VERSION),
            "currentMasterVersion": DEFAULT_VERSION,
            "currentNodeVersion": DEFAULT_VERSION,
            "releaseChannel": {"channel": channel or DEFAULT_CHANNEL},
            "ipAllocationPolicy": {
                "useIpAliases": True,
                "clusterIpv4Cidr": cluster_cidr,
                "servicesIpv4Cidr": services_cidr,
                "clusterIpv4CidrBlock": cluster_cidr,
                "servicesIpv4CidrBlock": services_cidr,
            },
            "defaultMaxPodsConstraint": {"maxPodsPerNode": str(MAX_PODS_PER_NODE)},
            "workloadIdentityConfig": {
                "workloadPool": f"{strip_project_prefix(project_id)}.{WORKLOAD_IDENTITY_SUFFIX}"
            },
            "masterAuth": {
                "clusterCaCertificate": base64.b64encode(
                    f"minis3ns-emulated-ca-for-{name}".encode()
                ).decode()
            },
            "loggingService": "logging.s3nsapis.fr/kubernetes",
            "monitoringService": "monitoring.s3nsapis.fr/kubernetes",
            "resourceLabels": as_dict(requested, "resourceLabels"),
            "createTime": now,
            "currentNodeCount": 0,
            "nodePools": [],
            "selfLink": self._link(project_id, location, f"clusters/{name}"),
            # Everything below is what a real Autopilot cluster always returns. The Terraform
            # provider's cluster Read dereferences these blocks without nil checks, so a thin
            # response does not merely lose fidelity — it panics the provider process.
            "networkConfig": {
                "network": f"projects/{project_id}/global/networks/"
                f"{_short(as_str(requested, 'network', 'default'))}",
                "subnetwork": f"projects/{project_id}/regions/{location}/subnetworks/"
                f"{_short(as_str(requested, 'subnetwork'))}",
                "defaultSnatStatus": {"disabled": False},
                "datapathProvider": "ADVANCED_DATAPATH",
                "serviceExternalIpsConfig": {"enabled": False},
                "dnsConfig": {"clusterDns": "PLATFORM_DEFAULT"},
                # Private nodes are a cluster-level default in the current API, and that is
                # where the provider reads them back from — not privateClusterConfig, which
                # only still carries them for compatibility.
                "defaultEnablePrivateNodes": bool(
                    as_dict(requested, "networkConfig").get("defaultEnablePrivateNodes")
                    or as_dict(requested, "privateClusterConfig").get("enablePrivateNodes")
                ),
            },
            "addonsConfig": {
                "httpLoadBalancing": {},
                "horizontalPodAutoscaling": {},
                "gcePersistentDiskCsiDriverConfig": {"enabled": True},
                "networkPolicyConfig": {"disabled": True},
                "dnsCacheConfig": {"enabled": False},
            },
            "nodePoolDefaults": {
                "nodeConfigDefaults": {
                    "loggingConfig": {"variantConfig": {"variant": "DEFAULT"}},
                    "gcfsConfig": {"enabled": True},
                }
            },
            "nodePoolAutoConfig": {"resourceManagerTags": {}},
            "autoscaling": {
                "enableNodeAutoprovisioning": True,
                "autoscalingProfile": "OPTIMIZE_UTILIZATION",
                # Claiming auto-provisioning without its defaults panics the Terraform
                # provider: flattenClusterAutoscaling dereferences this unconditionally.
                "autoprovisioningNodePoolDefaults": {
                    "oauthScopes": ["https://www.googleapis.com/auth/cloud-platform"],
                    "serviceAccount": "default",
                    "upgradeSettings": {
                        "maxSurge": 1,
                        "maxUnavailable": 0,
                        "strategy": "SURGE",
                    },
                    "management": {"autoUpgrade": True, "autoRepair": True},
                    "diskSizeGb": 100,
                    "diskType": machines.HYPERDISK_BALANCED.name,
                    "imageType": "COS_CONTAINERD",
                    "shieldedInstanceConfig": {
                        "enableSecureBoot": True,
                        "enableIntegrityMonitoring": True,
                    },
                },
                "resourceLimits": [
                    {"resourceType": "cpu", "minimum": "0", "maximum": "1000"},
                    {"resourceType": "memory", "minimum": "0", "maximum": "8000"},
                ],
            },
            "verticalPodAutoscaling": {"enabled": True},
            "shieldedNodes": {"enabled": True},
            "binaryAuthorization": {"evaluationMode": "DISABLED"},
            "databaseEncryption": _database_encryption(as_dict(requested, "databaseEncryption")),
            "notificationConfig": {"pubsub": {"enabled": False}},
            "securityPostureConfig": {
                "mode": "BASIC",
                "vulnerabilityMode": "VULNERABILITY_DISABLED",
            },
            "loggingConfig": {
                "componentConfig": {
                    "enableComponents": ["SYSTEM_COMPONENTS", "WORKLOADS"],
                }
            },
            "monitoringConfig": {
                "componentConfig": {"enableComponents": ["SYSTEM_COMPONENTS"]},
                "managedPrometheusConfig": {"enabled": True},
            },
            "meshCertificates": {"enableCertificates": False},
            "costManagementConfig": {"enabled": False},
            "enterpriseConfig": {"clusterTier": "STANDARD"},
            "masterAuthorizedNetworksConfig": _master_authorized_networks(
                as_dict(requested, "masterAuthorizedNetworksConfig"),
                as_dict(requested, "controlPlaneEndpointsConfig"),
            ),
            "maintenancePolicy": {"resourceVersion": "e3b0c442"},
            "legacyAbac": {},
            "labelFingerprint": "a9dc16a7",
            "etag": self.deps.ids.next_id()[:16],
            "id": self.deps.ids.next_id()[:32],
        }

    def _operation(
        self, project_id: str, location: str, operation_type: str, target_link: str
    ) -> dict[str, Any]:
        name = self.deps.ids.next_id("operation-")
        operation = container_operation(
            name=name,
            operation_type=operation_type,
            location=location,
            target_link=target_link,
            self_link=self._link(project_id, location, f"operations/{name}"),
            started_at=self.deps.clock.now_rfc3339(),
        )
        self.deps.store.put(OPERATIONS, self._key(project_id, location, name), operation)
        return operation

    def _key(self, project_id: str, location: str, name: str) -> str:
        return f"{project_id}/{location}/{name}"

    def _link(self, project_id: str, location: str, path: str) -> str:
        return self.deps.link_for(
            "container", f"/v1/projects/{project_id}/locations/{location}/{path}"
        )

    def _endpoint(self, seed: str) -> str:
        total = sum(ord(character) * (index + 1) for index, character in enumerate(seed))
        return f"10.{total % 254}.{total // 254 % 254}.{total // 3 % 254}"


def _short(value: str) -> str:
    return value.rstrip("/").rsplit("/", 1)[-1] if value else ""


def _ip_endpoints(control_plane: dict[str, Any]) -> dict[str, Any]:
    """``controlPlaneEndpointsConfig.ipEndpointsConfig``, where the current API keeps the
    control plane's reachability — and where the Terraform provider sends and reads it."""
    return as_dict(control_plane, "ipEndpointsConfig")


def _private_cluster_config(
    requested: dict[str, Any], control_plane: dict[str, Any], endpoint: str
) -> dict[str, Any]:
    """Private nodes and the control plane's endpoints.

    ``masterIpv4CidrBlock`` forces replacement when it comes back unset, so a private cluster
    could never reach a stable plan without echoing it. ``enablePrivateEndpoint`` is the
    legacy spelling of ``ipEndpointsConfig.enablePublicEndpoint`` and callers send one or the
    other, so both are honoured and both answers agree.
    """
    ip_endpoints = _ip_endpoints(control_plane)
    private_endpoint = bool(requested.get("enablePrivateEndpoint"))
    if "enablePublicEndpoint" in ip_endpoints:
        private_endpoint = not ip_endpoints["enablePublicEndpoint"]
    return {
        "enablePrivateNodes": bool(requested.get("enablePrivateNodes")),
        "enablePrivateEndpoint": private_endpoint,
        "masterIpv4CidrBlock": as_str(requested, "masterIpv4CidrBlock"),
        "privateEndpoint": endpoint,
        "publicEndpoint": endpoint,
    }


def _control_plane_endpoints(requested: dict[str, Any], endpoint: str) -> dict[str, Any]:
    """The current home of the control plane's DNS and IP endpoint configuration."""
    dns = as_dict(requested, "dnsEndpointConfig")
    ip_endpoints = _ip_endpoints(requested)
    return {
        "dnsEndpointConfig": {
            "allowExternalTraffic": bool(dns.get("allowExternalTraffic")),
            "enableK8sCertsViaDns": bool(dns.get("enableK8sCertsViaDns")),
            "enableK8sTokensViaDns": bool(dns.get("enableK8sTokensViaDns")),
            "endpoint": as_str(dns, "endpoint") or f"gke-{endpoint}.{GKE_DNS_SUFFIX}",
        },
        "ipEndpointsConfig": {
            "enabled": bool(ip_endpoints.get("enabled", True)),
            "enablePublicEndpoint": bool(ip_endpoints.get("enablePublicEndpoint", True)),
            "globalAccess": bool(ip_endpoints.get("globalAccess")),
            "privateEndpointSubnetwork": as_str(ip_endpoints, "privateEndpointSubnetwork"),
            "authorizedNetworksConfig": _authorized_networks(
                as_dict(ip_endpoints, "authorizedNetworksConfig")
            ),
            "privateEndpoint": endpoint,
            "publicEndpoint": endpoint,
        },
    }


def _database_encryption(requested: dict[str, Any]) -> dict[str, Any]:
    """Application-layer secrets encryption in etcd, under a customer-managed key.

    The key is only recorded — minis3ns encrypts nothing at rest in the first place.
    """
    key_name = as_str(requested, "keyName")
    encryption = {"state": as_str(requested, "state") or ("ENCRYPTED" if key_name else "DECRYPTED")}
    if key_name:
        encryption["keyName"] = key_name
    return encryption


def _authorized_networks(requested: dict[str, Any]) -> dict[str, Any]:
    """Which ranges may reach the control plane."""
    blocks = [
        {
            "cidrBlock": as_str(block, "cidrBlock"),
            "displayName": as_str(block, "displayName"),
        }
        for block in requested.get("cidrBlocks") or []
        if isinstance(block, dict)
    ]
    config: dict[str, Any] = {
        "gcpPublicCidrsAccessEnabled": bool(requested.get("gcpPublicCidrsAccessEnabled", True)),
    }
    if requested.get("enabled") or blocks:
        config["enabled"] = True
    if blocks:
        config["cidrBlocks"] = blocks
    return config


def _master_authorized_networks(
    requested: dict[str, Any], control_plane: dict[str, Any]
) -> dict[str, Any]:
    """The legacy spelling of ``ipEndpointsConfig.authorizedNetworksConfig``.

    The Terraform provider now sends the ranges only under the newer block, so reading just
    this one saw an empty list on every cluster the provider created.
    """
    nested = as_dict(_ip_endpoints(control_plane), "authorizedNetworksConfig")
    return _authorized_networks(requested or nested)
