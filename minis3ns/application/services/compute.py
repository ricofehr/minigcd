"""Compute Engine v1.

Control-plane only: instances are metadata that transition through the real status values,
expose real-looking addresses and self-links, and satisfy the client libraries and Terraform
— but nothing boots. Emulating a hypervisor is not what a local dev loop needs.

The S3NS restrictions are enforced here rather than in the routes, because they are business
rules about what Cloud de Confiance offers, not transport concerns. The hardware itself lives
in :mod:`minis3ns.domain.machines`.
"""

from __future__ import annotations

import ipaddress
from typing import Any, Iterable

from ...domain import machines
from ...domain.errors import AlreadyExists, FailedPrecondition, InvalidArgument, NotFound
from ...domain.names import numeric_id as _numeric_id
from ...domain.names import short_name as _short
from ...domain.names import synthetic_address, validate_gce_name
from ...domain.operation import OperationScope, OperationTarget, compute_operation
from ..payload import as_bool, as_dict, as_dict_list, as_float, as_int, as_list, as_str
from .base import ServiceDeps
from .compute_hybrid import HybridConnectivityMixin
from .compute_lb import LoadBalancingMixin

INSTANCES = "gce_instances"
DISKS = "gce_disks"
IMAGES = "gce_images"
SNAPSHOTS = "gce_snapshots"
NETWORKS = "gce_networks"
SUBNETWORKS = "gce_subnetworks"
FIREWALLS = "gce_firewalls"
ROUTES = "gce_routes"
ADDRESSES = "gce_addresses"
TEMPLATES = "gce_instance_templates"
INSTANCE_GROUPS = "gce_instance_groups"
INSTANCE_GROUP_MANAGERS = "gce_instance_group_managers"
OPERATIONS = "gce_operations"

DEFAULT_BOOT_DISK_GB = 100
_MAX_SUBNET_PROBE = 4096
"""Cap on addresses materialised when allocating; a /8 must not build 16M objects."""
DEFAULT_SUBNET_RANGE = "10.128.0.0/20"
EPHEMERAL_IP_PREFIX = "35.190"
OPERATION_USER = "minis3ns@localhost"


class ComputeService(LoadBalancingMixin, HybridConnectivityMixin):
    """Use cases for compute.s3nsapis.fr."""

    def __init__(self, deps: ServiceDeps):
        self.deps = deps

    # --- static catalogue: zones, regions and hardware -----------------------------------
    def list_zones(self, project_id: str) -> list[dict[str, Any]]:
        return [self.get_zone(project_id, zone) for zone in self.deps.universe.zone_names]

    def get_zone(self, project_id: str, zone: str) -> dict[str, Any]:
        self._require_zone(zone)
        return {
            "kind": "compute#zone",
            "id": _numeric_id(zone),
            "name": zone,
            "description": zone,
            "status": "UP",
            "region": self._link(project_id, f"regions/{self.deps.universe.region}"),
            "availableCpuPlatforms": ["Intel Sapphire Rapids", "Intel Ice Lake"],
            "selfLink": self._link(project_id, f"zones/{zone}"),
        }

    def list_regions(self, project_id: str) -> list[dict[str, Any]]:
        return [self.get_region(project_id, self.deps.universe.region)]

    def get_region(self, project_id: str, region: str) -> dict[str, Any]:
        self.deps.parity.check_location(region)
        return {
            "kind": "compute#region",
            "id": _numeric_id(region),
            "name": region,
            "description": region,
            "status": "UP",
            "zones": [
                self._link(project_id, f"zones/{zone}") for zone in self.deps.universe.zone_names
            ],
            "selfLink": self._link(project_id, f"regions/{region}"),
        }

    def list_machine_types(self, project_id: str, zone: str) -> list[dict[str, Any]]:
        self._require_zone(zone)
        return [self._machine_type_resource(project_id, zone, m) for m in machines.MACHINE_TYPES]

    def get_machine_type(self, project_id: str, zone: str, name: str) -> dict[str, Any]:
        self._require_zone(zone)
        machine = machines.machine_type(name)
        if machine is None:
            self.deps.parity.check_machine_type(name)
            raise NotFound(f"The resource 'machineTypes/{name}' was not found")
        return self._machine_type_resource(project_id, zone, machine)

    def list_disk_types(self, project_id: str, zone: str) -> list[dict[str, Any]]:
        self._require_zone(zone)
        return [self._disk_type_resource(project_id, zone, disk) for disk in machines.DISK_TYPES]

    def get_disk_type(self, project_id: str, zone: str, name: str) -> dict[str, Any]:
        self._require_zone(zone)
        disk = machines.disk_type(name)
        if disk is None:
            self.deps.parity.check_disk_type(name)
            raise NotFound(f"The resource 'diskTypes/{name}' was not found")
        return self._disk_type_resource(project_id, zone, disk)

    def list_accelerator_types(self, project_id: str, zone: str) -> list[dict[str, Any]]:
        self._require_zone(zone)
        return [
            {
                "kind": "compute#acceleratorType",
                "id": _numeric_id(accelerator.name),
                "name": accelerator.name,
                "description": accelerator.description,
                "zone": self._link(project_id, f"zones/{zone}"),
                "maximumCardsPerInstance": accelerator.maximum_cards_per_instance,
                "selfLink": self._link(
                    project_id, f"zones/{zone}/acceleratorTypes/{accelerator.name}"
                ),
            }
            for accelerator in machines.ACCELERATOR_TYPES
        ]

    # --- networks -----------------------------------------------------------------------
    def insert_network(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        name = _required_name(payload)
        key = f"{project_id}/{name}"
        if self.deps.store.get(NETWORKS, key) is not None:
            raise AlreadyExists(f"The resource 'networks/{name}' already exists")

        network = {
            "kind": "compute#network",
            "id": _numeric_id(key),
            "name": name,
            "description": as_str(payload, "description"),
            "autoCreateSubnetworks": as_bool(payload, "autoCreateSubnetworks"),
            "routingConfig": as_dict(payload, "routingConfig", {"routingMode": "REGIONAL"}),
            "mtu": as_int(payload, "mtu", 1460),
            # Omitting this makes `tofu plan` propose an in-place update forever: the
            # provider defaults it and then sees the API not returning it as drift.
            "networkFirewallPolicyEnforcementOrder": as_str(
                payload, "networkFirewallPolicyEnforcementOrder", "AFTER_CLASSIC_FIREWALL"
            ),
            "subnetworks": [],
            "creationTimestamp": self.deps.clock.now_rfc3339(),
            "selfLink": self._link(project_id, f"global/networks/{name}"),
        }
        self.deps.store.put(NETWORKS, key, network)
        return self._operation(project_id, "insert", network["selfLink"], OperationScope.GLOBAL)

    def get_network(self, project_id: str, name: str) -> dict[str, Any]:
        network = self.deps.store.get(NETWORKS, f"{project_id}/{name}")
        if network is None:
            raise NotFound(
                f"The resource 'projects/{project_id}/global/networks/{name}' was not found"
            )
        network["subnetworks"] = [
            subnetwork["selfLink"]
            for subnetwork in self._scan(SUBNETWORKS, project_id)
            if _short(subnetwork["network"]) == name
        ]
        return network

    def list_networks(self, project_id: str) -> list[dict[str, Any]]:
        return [
            self.get_network(project_id, network["name"])
            for network in self._scan(NETWORKS, project_id)
        ]

    def delete_network(self, project_id: str, name: str) -> dict[str, Any]:
        network = self.get_network(project_id, name)
        if network["subnetworks"]:
            raise FailedPrecondition(
                f"The network resource 'networks/{name}' is already being used by a subnetwork"
            )
        self.deps.store.delete(NETWORKS, f"{project_id}/{name}")
        return self._operation(project_id, "delete", network["selfLink"], OperationScope.GLOBAL)

    # --- subnetworks --------------------------------------------------------------------
    def insert_subnetwork(
        self, project_id: str, region: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self._require_region(region)
        name = _required_name(payload)
        network = payload.get("network", "")
        self._require_network(project_id, network)

        key = f"{project_id}/{region}/{name}"
        if self.deps.store.get(SUBNETWORKS, key) is not None:
            raise AlreadyExists(f"The resource 'subnetworks/{name}' already exists")

        ip_cidr_range = as_str(payload, "ipCidrRange", DEFAULT_SUBNET_RANGE)
        parse_cidr(ip_cidr_range)

        subnetwork = {
            "kind": "compute#subnetwork",
            "id": _numeric_id(key),
            "name": name,
            "network": self._link(project_id, f"global/networks/{_short(network)}"),
            "ipCidrRange": ip_cidr_range,
            "region": self._link(project_id, f"regions/{region}"),
            "gatewayAddress": _first_host(ip_cidr_range),
            "privateIpGoogleAccess": as_bool(payload, "privateIpGoogleAccess"),
            "purpose": as_str(payload, "purpose", "PRIVATE"),
            "stackType": as_str(payload, "stackType", "IPV4_ONLY"),
            "creationTimestamp": self.deps.clock.now_rfc3339(),
            "selfLink": self._link(project_id, f"regions/{region}/subnetworks/{name}"),
        }
        # A proxy-only subnet carries the role that says whether it is the live one; a regional
        # load balancer needs one, so dropping the field made every plan propose adding it.
        if payload.get("role"):
            subnetwork["role"] = as_str(payload, "role")
        if payload.get("logConfig"):
            subnetwork["logConfig"] = self._flow_logs(as_dict(payload, "logConfig"))
        self.deps.store.put(SUBNETWORKS, key, subnetwork)
        return self._operation(
            project_id, "insert", subnetwork["selfLink"], OperationScope.REGIONAL, region
        )

    def _flow_logs(self, config: dict[str, Any]) -> dict[str, Any]:
        """VPC flow logs. Every field the provider defaults has to come back or plans drift."""
        log_config = {
            "enable": as_bool(config, "enable", True),
            "aggregationInterval": as_str(config, "aggregationInterval", "INTERVAL_5_SEC"),
            "metadata": as_str(config, "metadata", "INCLUDE_ALL_METADATA"),
            "filterExpr": as_str(config, "filterExpr", "true"),
        }
        log_config["flowSampling"] = as_float(config, "flowSampling", 0.5)
        if config.get("metadataFields"):
            log_config["metadataFields"] = as_list(config, "metadataFields")
        return log_config

    def get_subnetwork(self, project_id: str, region: str, name: str) -> dict[str, Any]:
        subnetwork = self.deps.store.get(SUBNETWORKS, f"{project_id}/{region}/{name}")
        if subnetwork is None:
            raise NotFound(f"The resource 'regions/{region}/subnetworks/{name}' was not found")
        return subnetwork

    def list_subnetworks(self, project_id: str, region: str) -> list[dict[str, Any]]:
        return [item for _, item in self.deps.store.scan(SUBNETWORKS, f"{project_id}/{region}/")]

    def delete_subnetwork(self, project_id: str, region: str, name: str) -> dict[str, Any]:
        subnetwork = self.get_subnetwork(project_id, region, name)
        self.deps.store.delete(SUBNETWORKS, f"{project_id}/{region}/{name}")
        return self._operation(
            project_id, "delete", subnetwork["selfLink"], OperationScope.REGIONAL, region
        )

    def expand_subnetwork(
        self, project_id: str, region: str, name: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        subnetwork = self.get_subnetwork(project_id, region, name)
        expanded = as_str(payload, "ipCidrRange", subnetwork["ipCidrRange"])
        parse_cidr(expanded)
        subnetwork["ipCidrRange"] = expanded
        subnetwork["gatewayAddress"] = _first_host(expanded)
        self.deps.store.put(SUBNETWORKS, f"{project_id}/{region}/{name}", subnetwork)
        return self._operation(
            project_id, "expandIpCidrRange", subnetwork["selfLink"], OperationScope.REGIONAL, region
        )

    # --- firewalls and routes -----------------------------------------------------------
    def insert_firewall(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        name = _required_name(payload)
        self._require_network(project_id, payload.get("network", ""))
        key = f"{project_id}/{name}"
        if self.deps.store.get(FIREWALLS, key) is not None:
            raise AlreadyExists(f"The resource 'firewalls/{name}' already exists")

        firewall = {
            "kind": "compute#firewall",
            "id": _numeric_id(key),
            "name": name,
            "description": as_str(payload, "description"),
            "network": self._link(
                project_id, f"global/networks/{_short(as_str(payload, 'network'))}"
            ),
            "priority": as_int(payload, "priority", 1000),
            "direction": as_str(payload, "direction", "INGRESS"),
            "allowed": as_list(payload, "allowed"),
            "denied": as_list(payload, "denied"),
            "sourceRanges": as_list(payload, "sourceRanges"),
            "destinationRanges": as_list(payload, "destinationRanges"),
            "targetTags": as_list(payload, "targetTags"),
            "sourceTags": as_list(payload, "sourceTags"),
            "disabled": as_bool(payload, "disabled"),
            "logConfig": as_dict(payload, "logConfig", {"enable": False}),
            "creationTimestamp": self.deps.clock.now_rfc3339(),
            "selfLink": self._link(project_id, f"global/firewalls/{name}"),
        }
        self.deps.store.put(FIREWALLS, key, firewall)
        return self._operation(project_id, "insert", firewall["selfLink"], OperationScope.GLOBAL)

    def get_firewall(self, project_id: str, name: str) -> dict[str, Any]:
        firewall = self.deps.store.get(FIREWALLS, f"{project_id}/{name}")
        if firewall is None:
            raise NotFound(f"The resource 'firewalls/{name}' was not found")
        return firewall

    def list_firewalls(self, project_id: str) -> list[dict[str, Any]]:
        return self._scan(FIREWALLS, project_id)

    def patch_firewall(self, project_id: str, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        firewall = self.get_firewall(project_id, name)
        for field in ("allowed", "denied", "sourceRanges", "targetTags", "priority", "disabled"):
            if field in payload:
                firewall[field] = payload[field]
        self.deps.store.put(FIREWALLS, f"{project_id}/{name}", firewall)
        return self._operation(project_id, "patch", firewall["selfLink"], OperationScope.GLOBAL)

    def delete_firewall(self, project_id: str, name: str) -> dict[str, Any]:
        firewall = self.get_firewall(project_id, name)
        self.deps.store.delete(FIREWALLS, f"{project_id}/{name}")
        return self._operation(project_id, "delete", firewall["selfLink"], OperationScope.GLOBAL)

    def insert_route(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        name = _required_name(payload)
        self._require_network(project_id, payload.get("network", ""))
        key = f"{project_id}/{name}"
        if self.deps.store.get(ROUTES, key) is not None:
            raise AlreadyExists(f"The resource 'routes/{name}' already exists")

        route = {
            "kind": "compute#route",
            "id": _numeric_id(key),
            "name": name,
            "network": self._link(
                project_id, f"global/networks/{_short(as_str(payload, 'network'))}"
            ),
            "destRange": as_str(payload, "destRange", "0.0.0.0/0"),
            "priority": as_int(payload, "priority", 1000),
            "tags": as_list(payload, "tags"),
            "nextHopGateway": payload.get("nextHopGateway"),
            "nextHopIp": payload.get("nextHopIp"),
            "creationTimestamp": self.deps.clock.now_rfc3339(),
            "selfLink": self._link(project_id, f"global/routes/{name}"),
        }
        self.deps.store.put(ROUTES, key, route)
        return self._operation(project_id, "insert", route["selfLink"], OperationScope.GLOBAL)

    def get_route(self, project_id: str, name: str) -> dict[str, Any]:
        route = self.deps.store.get(ROUTES, f"{project_id}/{name}")
        if route is None:
            raise NotFound(f"The resource 'routes/{name}' was not found")
        return route

    def list_routes(self, project_id: str) -> list[dict[str, Any]]:
        return self._scan(ROUTES, project_id)

    def delete_route(self, project_id: str, name: str) -> dict[str, Any]:
        route = self.get_route(project_id, name)
        self.deps.store.delete(ROUTES, f"{project_id}/{name}")
        return self._operation(project_id, "delete", route["selfLink"], OperationScope.GLOBAL)

    # --- addresses ----------------------------------------------------------------------
    def insert_address(
        self, project_id: str, region: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self._require_region(region)
        name = _required_name(payload)
        key = f"{project_id}/{region}/{name}"
        if self.deps.store.get(ADDRESSES, key) is not None:
            raise AlreadyExists(f"The resource 'addresses/{name}' already exists")

        address = {
            "kind": "compute#address",
            "id": _numeric_id(key),
            "name": name,
            "address": as_str(payload, "address") or self._allocate_external_ip(key),
            "addressType": as_str(payload, "addressType", "EXTERNAL"),
            "status": "RESERVED",
            "region": self._link(project_id, f"regions/{region}"),
            "networkTier": as_str(payload, "networkTier", "PREMIUM"),
            "labels": as_dict(payload, "labels"),
            "labelFingerprint": self.deps.ids.next_id()[:11],
            "creationTimestamp": self.deps.clock.now_rfc3339(),
            "selfLink": self._link(project_id, f"regions/{region}/addresses/{name}"),
        }
        self.deps.store.put(ADDRESSES, key, address)
        return self._operation(
            project_id, "insert", address["selfLink"], OperationScope.REGIONAL, region
        )

    def get_address(self, project_id: str, region: str, name: str) -> dict[str, Any]:
        address = self.deps.store.get(ADDRESSES, f"{project_id}/{region}/{name}")
        if address is None:
            raise NotFound(f"The resource 'regions/{region}/addresses/{name}' was not found")
        return address

    def list_addresses(self, project_id: str, region: str) -> list[dict[str, Any]]:
        return [item for _, item in self.deps.store.scan(ADDRESSES, f"{project_id}/{region}/")]

    def set_address_labels(
        self, project_id: str, region: str, name: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        """The Terraform provider labels every address it creates, so this is not optional."""
        address = self.get_address(project_id, region, name)
        address["labels"] = as_dict(payload, "labels")
        address["labelFingerprint"] = self.deps.ids.next_id()[:11]
        self.deps.store.put(ADDRESSES, f"{project_id}/{region}/{name}", address)
        return self._operation(
            project_id, "setLabels", address["selfLink"], OperationScope.REGIONAL, region
        )

    def delete_address(self, project_id: str, region: str, name: str) -> dict[str, Any]:
        address = self.get_address(project_id, region, name)
        self.deps.store.delete(ADDRESSES, f"{project_id}/{region}/{name}")
        return self._operation(
            project_id, "delete", address["selfLink"], OperationScope.REGIONAL, region
        )

    # --- images and snapshots -----------------------------------------------------------
    def list_images(self, project_id: str) -> list[dict[str, Any]]:
        """Public S3NS images plus anything the project created itself."""
        catalogued = [
            self._image_resource(family, project_id) for family in machines.IMAGE_FAMILIES
        ]
        return catalogued + self._scan(IMAGES, project_id)

    def get_image(self, project_id: str, name: str) -> dict[str, Any]:
        for family in machines.IMAGE_FAMILIES:
            if family.name == name:
                return self._image_resource(family, project_id)
        image = self.deps.store.get(IMAGES, f"{project_id}/{name}")
        if image is None:
            raise NotFound(f"The resource 'images/{name}' was not found")
        return image

    def get_image_from_family(self, project_id: str, family: str) -> dict[str, Any]:
        known = machines.image_family(family)
        if known is not None:
            return self._image_resource(known, project_id)
        for image in self._scan(IMAGES, project_id):
            if image.get("family") == family:
                return image
        self.deps.parity.check_image_architecture(_architecture_of(family))
        raise NotFound(
            f"The resource 'projects/{project_id}/global/images/family/{family}' was not found"
        )

    def insert_image(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        name = _required_name(payload)
        self.deps.parity.check_image_architecture(as_str(payload, "architecture"))
        key = f"{project_id}/{name}"
        if self.deps.store.get(IMAGES, key) is not None:
            raise AlreadyExists(f"The resource 'images/{name}' already exists")

        image = {
            "kind": "compute#image",
            "id": _numeric_id(key),
            "name": name,
            "family": as_str(payload, "family"),
            "description": as_str(payload, "description"),
            "architecture": as_str(payload, "architecture", machines.ARCHITECTURE_X86),
            "diskSizeGb": str(as_int(payload, "diskSizeGb", DEFAULT_BOOT_DISK_GB)),
            "sourceDisk": as_str(payload, "sourceDisk"),
            "status": "READY",
            "creationTimestamp": self.deps.clock.now_rfc3339(),
            "selfLink": self._link(project_id, f"global/images/{name}"),
        }
        self.deps.store.put(IMAGES, key, image)
        return self._operation(project_id, "insert", image["selfLink"], OperationScope.GLOBAL)

    def delete_image(self, project_id: str, name: str) -> dict[str, Any]:
        if any(family.name == name for family in machines.IMAGE_FAMILIES):
            raise FailedPrecondition(
                f"Image {name!r} is a public Cloud de Confiance image and cannot be deleted."
            )
        image = self.get_image(project_id, name)
        self.deps.store.delete(IMAGES, f"{project_id}/{name}")
        return self._operation(project_id, "delete", image["selfLink"], OperationScope.GLOBAL)

    def get_snapshot(self, project_id: str, name: str) -> dict[str, Any]:
        snapshot = self.deps.store.get(SNAPSHOTS, f"{project_id}/{name}")
        if snapshot is None:
            raise NotFound(f"The resource 'snapshots/{name}' was not found")
        return snapshot

    def list_snapshots(self, project_id: str) -> list[dict[str, Any]]:
        return self._scan(SNAPSHOTS, project_id)

    def delete_snapshot(self, project_id: str, name: str) -> dict[str, Any]:
        snapshot = self.get_snapshot(project_id, name)
        self.deps.store.delete(SNAPSHOTS, f"{project_id}/{name}")
        return self._operation(project_id, "delete", snapshot["selfLink"], OperationScope.GLOBAL)

    # --- disks --------------------------------------------------------------------------
    def insert_disk(self, project_id: str, zone: str, payload: dict[str, Any]) -> dict[str, Any]:
        self._require_zone(zone)
        name = _required_name(payload)
        disk = self._create_disk(project_id, zone, payload, name)
        return self._operation(project_id, "insert", disk["selfLink"], OperationScope.ZONAL, zone)

    def get_disk(self, project_id: str, zone: str, name: str) -> dict[str, Any]:
        disk = self.deps.store.get(DISKS, f"{project_id}/{zone}/{name}")
        if disk is None:
            raise NotFound(f"The resource 'zones/{zone}/disks/{name}' was not found")
        return disk

    def list_disks(self, project_id: str, zone: str) -> list[dict[str, Any]]:
        return [item for _, item in self.deps.store.scan(DISKS, f"{project_id}/{zone}/")]

    def delete_disk(self, project_id: str, zone: str, name: str) -> dict[str, Any]:
        disk = self.get_disk(project_id, zone, name)
        if disk["users"]:
            raise FailedPrecondition(
                f"The disk resource 'disks/{name}' is already being used by "
                f"'{_short(disk['users'][0])}'"
            )
        self.deps.store.delete(DISKS, f"{project_id}/{zone}/{name}")
        return self._operation(project_id, "delete", disk["selfLink"], OperationScope.ZONAL, zone)

    def resize_disk(
        self, project_id: str, zone: str, name: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        disk = self.get_disk(project_id, zone, name)
        requested = as_int(payload, "sizeGb")
        if requested < int(disk["sizeGb"]):
            raise InvalidArgument(
                f"Invalid resize request: new size {requested} GB is smaller than the current "
                f"size {disk['sizeGb']} GB"
            )
        disk["sizeGb"] = str(requested)
        self.deps.store.put(DISKS, f"{project_id}/{zone}/{name}", disk)
        self._sync_attached_disk_size(project_id, zone, disk)
        return self._operation(project_id, "resize", disk["selfLink"], OperationScope.ZONAL, zone)

    def _sync_attached_disk_size(self, project_id: str, zone: str, disk: dict[str, Any]) -> None:
        """Instances embed the disk size; leaving it stale makes the two resources disagree."""
        for user in disk["users"]:
            instance = self.deps.store.get(INSTANCES, f"{project_id}/{zone}/{_short(user)}")
            if instance is None:
                continue
            for attached in instance["disks"]:
                if _short(attached["source"]) == disk["name"]:
                    attached["diskSizeGb"] = disk["sizeGb"]
            self.deps.store.put(INSTANCES, f"{project_id}/{zone}/{_short(user)}", instance)

    def create_snapshot(
        self, project_id: str, zone: str, disk_name: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        disk = self.get_disk(project_id, zone, disk_name)
        name = _required_name(payload)
        snapshot = {
            "kind": "compute#snapshot",
            "id": _numeric_id(f"{project_id}/{name}"),
            "name": name,
            "status": "READY",
            "sourceDisk": disk["selfLink"],
            "diskSizeGb": disk["sizeGb"],
            "storageBytes": "0",
            "creationTimestamp": self.deps.clock.now_rfc3339(),
            "selfLink": self._link(project_id, f"global/snapshots/{name}"),
        }
        self.deps.store.put(SNAPSHOTS, f"{project_id}/{name}", snapshot)
        return self._operation(
            project_id, "createSnapshot", snapshot["selfLink"], OperationScope.ZONAL, zone
        )

    # --- instances ----------------------------------------------------------------------
    def insert_instance(
        self, project_id: str, zone: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self._require_zone(zone)
        name = _required_name(payload)
        key = f"{project_id}/{zone}/{name}"
        if self.deps.store.get(INSTANCES, key) is not None:
            raise AlreadyExists(f"The resource 'instances/{name}' already exists")

        machine_type_name = _short(as_str(payload, "machineType"))
        if not machine_type_name:
            raise InvalidArgument("Field 'machineType' is required.")
        self._check_instance_properties(project_id, payload)

        # Interfaces first: they only read. Disks are built last because building them
        # writes real disk resources, and a later failure used to leave orphans behind that
        # made an identical retry fail forever with 409.
        interfaces = self._build_network_interfaces(project_id, zone, payload, key)
        self._validate_instance_disks(project_id, zone, payload, name)
        disks = self._build_instance_disks(project_id, zone, payload, name)

        instance = {
            "kind": "compute#instance",
            "id": _numeric_id(key),
            "name": name,
            "description": payload.get("description", ""),
            "machineType": self._link(project_id, f"zones/{zone}/machineTypes/{machine_type_name}"),
            "status": "RUNNING",
            "zone": self._link(project_id, f"zones/{zone}"),
            "canIpForward": as_bool(payload, "canIpForward"),
            "networkInterfaces": interfaces,
            "disks": disks,
            "metadata": as_dict(payload, "metadata", {"kind": "compute#metadata", "items": []}),
            "serviceAccounts": as_list(payload, "serviceAccounts"),
            "scheduling": _scheduling(as_dict(payload, "scheduling")),
            "shieldedInstanceConfig": {
                "enableSecureBoot": False,
                "enableVtpm": True,
                "enableIntegrityMonitoring": True,
                **as_dict(payload, "shieldedInstanceConfig"),
            },
            "guestAccelerators": as_dict_list(payload, "guestAccelerators"),
            "labels": as_dict(payload, "labels"),
            "tags": as_dict(payload, "tags", {"items": []}),
            "cpuPlatform": "Intel Sapphire Rapids",
            "creationTimestamp": self.deps.clock.now_rfc3339(),
            "lastStartTimestamp": self.deps.clock.now_rfc3339(),
            "selfLink": self._link(project_id, f"zones/{zone}/instances/{name}"),
        }
        self.deps.store.put(INSTANCES, key, instance)
        self._mark_disks_in_use(project_id, zone, disks, instance["selfLink"])
        return self._operation(
            project_id, "insert", instance["selfLink"], OperationScope.ZONAL, zone
        )

    def get_instance(self, project_id: str, zone: str, name: str) -> dict[str, Any]:
        instance = self.deps.store.get(INSTANCES, f"{project_id}/{zone}/{name}")
        if instance is None:
            raise NotFound(f"The resource 'zones/{zone}/instances/{name}' was not found")
        return instance

    def list_instances(self, project_id: str, zone: str) -> list[dict[str, Any]]:
        return [item for _, item in self.deps.store.scan(INSTANCES, f"{project_id}/{zone}/")]

    def aggregated_instances(self, project_id: str) -> dict[str, Any]:
        """``instances.aggregatedList`` — keyed by ``zones/<zone>``, every zone present."""
        items: dict[str, Any] = {}
        for zone in self.deps.universe.zone_names:
            instances = self.list_instances(project_id, zone)
            if instances:
                items[f"zones/{zone}"] = {"instances": instances}
            else:
                items[f"zones/{zone}"] = {
                    "warning": {"code": "NO_RESULTS_ON_PAGE", "message": f"No instances in {zone}"}
                }
        return items

    def delete_instance(self, project_id: str, zone: str, name: str) -> dict[str, Any]:
        instance = self.get_instance(project_id, zone, name)
        for attached in instance["disks"]:
            disk_name = _short(attached["source"])
            self._release_disk(project_id, zone, disk_name, instance["selfLink"])
            remaining = self.deps.store.get(DISKS, f"{project_id}/{zone}/{disk_name}")
            if attached.get("autoDelete") and remaining is not None and not remaining["users"]:
                self.deps.store.delete(DISKS, f"{project_id}/{zone}/{disk_name}")
        self.deps.store.delete(INSTANCES, f"{project_id}/{zone}/{name}")
        return self._operation(
            project_id, "delete", instance["selfLink"], OperationScope.ZONAL, zone
        )

    def set_instance_status(
        self, project_id: str, zone: str, name: str, operation_type: str, status: str
    ) -> dict[str, Any]:
        instance = self.get_instance(project_id, zone, name)
        instance["status"] = status
        if status == "RUNNING":
            instance["lastStartTimestamp"] = self.deps.clock.now_rfc3339()
        else:
            instance["lastStopTimestamp"] = self.deps.clock.now_rfc3339()
        self.deps.store.put(INSTANCES, f"{project_id}/{zone}/{name}", instance)
        return self._operation(
            project_id, operation_type, instance["selfLink"], OperationScope.ZONAL, zone
        )

    def set_machine_type(
        self, project_id: str, zone: str, name: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        instance = self.get_instance(project_id, zone, name)
        if instance["status"] != "TERMINATED":
            raise FailedPrecondition(
                f"Instance '{name}' must be stopped before its machine type can be changed"
            )
        machine_type_name = _short(as_str(payload, "machineType"))
        self.deps.parity.check_machine_type(machine_type_name)
        instance["machineType"] = self._link(
            project_id, f"zones/{zone}/machineTypes/{machine_type_name}"
        )
        self.deps.store.put(INSTANCES, f"{project_id}/{zone}/{name}", instance)
        return self._operation(
            project_id, "setMachineType", instance["selfLink"], OperationScope.ZONAL, zone
        )

    def set_instance_field(
        self, project_id: str, zone: str, name: str, field: str, value: Any, operation_type: str
    ) -> dict[str, Any]:
        instance = self.get_instance(project_id, zone, name)
        instance[field] = value
        self.deps.store.put(INSTANCES, f"{project_id}/{zone}/{name}", instance)
        return self._operation(
            project_id, operation_type, instance["selfLink"], OperationScope.ZONAL, zone
        )

    def attach_disk(
        self, project_id: str, zone: str, name: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        instance = self.get_instance(project_id, zone, name)
        source = as_str(payload, "source")
        disk = self.get_disk(project_id, zone, _short(source))
        attached = {
            "kind": "compute#attachedDisk",
            "type": as_str(payload, "type", "PERSISTENT"),
            "mode": as_str(payload, "mode", "READ_WRITE"),
            "source": disk["selfLink"],
            "deviceName": as_str(payload, "deviceName", disk["name"]),
            "index": max((entry["index"] for entry in instance["disks"]), default=-1) + 1,
            "boot": False,
            "diskSizeGb": disk["sizeGb"],
            "autoDelete": as_bool(payload, "autoDelete"),
        }
        instance["disks"].append(attached)
        self.deps.store.put(INSTANCES, f"{project_id}/{zone}/{name}", instance)
        self._mark_disks_in_use(project_id, zone, [attached], instance["selfLink"])
        return self._operation(
            project_id, "attachDisk", instance["selfLink"], OperationScope.ZONAL, zone
        )

    def detach_disk(
        self, project_id: str, zone: str, name: str, device_name: str
    ) -> dict[str, Any]:
        instance = self.get_instance(project_id, zone, name)
        remaining = [d for d in instance["disks"] if d.get("deviceName") != device_name]
        if len(remaining) == len(instance["disks"]):
            raise NotFound(f"Device '{device_name}' is not attached to instance '{name}'")
        detached = next(d for d in instance["disks"] if d.get("deviceName") == device_name)
        instance["disks"] = remaining
        self.deps.store.put(INSTANCES, f"{project_id}/{zone}/{name}", instance)
        self._release_disk(project_id, zone, _short(detached["source"]), instance["selfLink"])
        return self._operation(
            project_id, "detachDisk", instance["selfLink"], OperationScope.ZONAL, zone
        )

    # --- instance templates and managed instance groups ---------------------------------
    def insert_template(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        name = _required_name(payload)
        properties = as_dict(payload, "properties")
        # A template is a VM specification, so it gets the VM rules. Checking only some of
        # them let the exact payload instances.insert refuses through the template and MIG
        # path — a false green on config Cloud de Confiance would reject at deploy time.
        self._check_instance_properties(project_id, properties)

        key = f"{project_id}/{name}"
        if self.deps.store.get(TEMPLATES, key) is not None:
            raise AlreadyExists(f"The resource 'instanceTemplates/{name}' already exists")

        template = {
            "kind": "compute#instanceTemplate",
            "id": _numeric_id(key),
            "name": name,
            "description": as_str(payload, "description"),
            "properties": properties,
            "creationTimestamp": self.deps.clock.now_rfc3339(),
            "selfLink": self._link(project_id, f"global/instanceTemplates/{name}"),
        }
        self.deps.store.put(TEMPLATES, key, template)
        return self._operation(
            project_id,
            "insert",
            template["selfLink"],
            OperationScope.GLOBAL,
            target_id=template["id"],
        )

    def _check_instance_properties(self, project_id: str, properties: dict[str, Any]) -> None:
        """The S3NS rules that apply to any VM specification, template or instance alike."""
        machine_type_name = _short(as_str(properties, "machineType"))
        if machine_type_name:
            self.deps.parity.check_machine_type(machine_type_name)
        scheduling = as_dict(properties, "scheduling")
        self.deps.parity.check_scheduling(scheduling)
        _require_spot_terminates(scheduling)
        self.deps.parity.check_confidential(as_dict(properties, "confidentialInstanceConfig"))
        for accelerator in as_dict_list(properties, "guestAccelerators"):
            self.deps.parity.check_accelerator(
                as_str(accelerator, "acceleratorType"), machine_type_name
            )
        for attached in as_dict_list(properties, "disks"):
            initialize = as_dict(attached, "initializeParams")
            if initialize.get("diskType"):
                self.deps.parity.check_disk_type(as_str(initialize, "diskType"))
        for interface in as_dict_list(properties, "networkInterfaces"):
            network = as_str(interface, "network")
            if network:
                self._require_network(project_id, network)

    def get_template(self, project_id: str, name: str) -> dict[str, Any]:
        """Instance templates are addressable by name *or* by numeric id, as on Google Cloud.

        The Terraform provider reads back the id the insert returned rather than the name it
        sent, so a name-only lookup fails the apply it just performed.
        """
        template = self.deps.store.get(TEMPLATES, f"{project_id}/{name}")
        if template is not None:
            return template
        for _, candidate in self.deps.store.scan(TEMPLATES, f"{project_id}/"):
            if candidate.get("id") == name:
                return candidate
        raise NotFound(f"The resource 'instanceTemplates/{name}' was not found")

    def list_templates(self, project_id: str) -> list[dict[str, Any]]:
        return self._scan(TEMPLATES, project_id)

    def delete_template(self, project_id: str, name: str) -> dict[str, Any]:
        # Deleted by the resolved name, not by whatever the caller addressed it with: a
        # delete by numeric id would otherwise answer 200 and leave the template behind.
        template = self.get_template(project_id, name)
        self.deps.store.delete(TEMPLATES, f"{project_id}/{template['name']}")
        return self._operation(project_id, "delete", template["selfLink"], OperationScope.GLOBAL)

    def _template_link(self, project_id: str, reference: str) -> str:
        """Resolve a template reference — bare name, numeric id or URL — to its canonical link.

        The group has to answer with one stable form or every plan reads as a change. A
        reference naming another project keeps it: templates are commonly shared from one, and
        resolving it locally would either find the wrong template or blame the wrong project.
        """
        owner = _project_of(reference, project_id)
        template = self.get_template(owner, _short(reference))
        return self._link(owner, f"global/instanceTemplates/{template['name']}")

    # --- instance groups ----------------------------------------------------------------
    # The unmanaged kind, which is what a load balancer backend points at when the instances
    # are not managed by a group manager. A manager materialises one of these too, so the
    # ``instanceGroup`` link it advertises resolves.

    def insert_instance_group(
        self, project_id: str, zone: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self._require_zone(zone)
        name = _required_name(payload)
        key = f"{project_id}/{zone}/{name}"
        if self.deps.store.get(INSTANCE_GROUPS, key) is not None:
            raise AlreadyExists(f"The resource 'instanceGroups/{name}' already exists")

        network = as_str(payload, "network")
        if network:
            self._require_network(project_id, network)
        group = self._new_instance_group(project_id, zone, name, network)
        group["description"] = as_str(payload, "description")
        group["namedPorts"] = as_dict_list(payload, "namedPorts")
        self.deps.store.put(INSTANCE_GROUPS, key, group)
        return self._operation(project_id, "insert", group["selfLink"], OperationScope.ZONAL, zone)

    def _new_instance_group(
        self, project_id: str, zone: str, name: str, network: str = ""
    ) -> dict[str, Any]:
        return {
            "kind": "compute#instanceGroup",
            # Seeded with the collection too: a manager and the group it owns share a name,
            # and on real Compute Engine they are still two resources with two ids.
            "id": _numeric_id(f"{project_id}/{zone}/instanceGroups/{name}"),
            "name": name,
            "description": "",
            "network": (
                self._link(project_id, f"global/networks/{_short(network)}") if network else ""
            ),
            "namedPorts": [],
            "members": [],
            "size": 0,
            "zone": self._link(project_id, f"zones/{zone}"),
            "creationTimestamp": self.deps.clock.now_rfc3339(),
            "selfLink": self._link(project_id, f"zones/{zone}/instanceGroups/{name}"),
        }

    def get_instance_group(self, project_id: str, zone: str, name: str) -> dict[str, Any]:
        group = self.deps.store.get(INSTANCE_GROUPS, f"{project_id}/{zone}/{name}")
        if group is None:
            raise NotFound(f"The resource 'zones/{zone}/instanceGroups/{name}' was not found")
        return group

    def list_instance_groups(self, project_id: str, zone: str) -> list[dict[str, Any]]:
        return [item for _, item in self.deps.store.scan(INSTANCE_GROUPS, f"{project_id}/{zone}/")]

    def list_instance_group_instances(
        self, project_id: str, zone: str, name: str
    ) -> list[dict[str, Any]]:
        group = self.get_instance_group(project_id, zone, name)
        return [{"instance": member, "status": "RUNNING"} for member in group["members"]]

    def set_instance_group_members(
        self, project_id: str, zone: str, name: str, payload: dict[str, Any], attach: bool
    ) -> dict[str, Any]:
        """``addInstances`` and ``removeInstances`` — the same edit in both directions."""
        group = self.get_instance_group(project_id, zone, name)
        named = {
            self.get_instance(project_id, zone, _short(as_str(entry, "instance")))["selfLink"]
            for entry in as_dict_list(payload, "instances")
        }
        members = set(group["members"])
        group["members"] = sorted(members | named if attach else members - named)
        group["size"] = len(group["members"])
        self.deps.store.put(INSTANCE_GROUPS, f"{project_id}/{zone}/{name}", group)
        return self._operation(
            project_id,
            "addInstances" if attach else "removeInstances",
            group["selfLink"],
            OperationScope.ZONAL,
            zone,
        )

    def set_instance_group_named_ports(
        self, project_id: str, zone: str, name: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        group = self.get_instance_group(project_id, zone, name)
        group["namedPorts"] = as_dict_list(payload, "namedPorts")
        self.deps.store.put(INSTANCE_GROUPS, f"{project_id}/{zone}/{name}", group)
        return self._operation(
            project_id, "setNamedPorts", group["selfLink"], OperationScope.ZONAL, zone
        )

    def delete_instance_group(self, project_id: str, zone: str, name: str) -> dict[str, Any]:
        group = self.get_instance_group(project_id, zone, name)
        self.deps.store.delete(INSTANCE_GROUPS, f"{project_id}/{zone}/{name}")
        return self._operation(project_id, "delete", group["selfLink"], OperationScope.ZONAL, zone)

    def insert_instance_group_manager(
        self, project_id: str, zone: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self._require_zone(zone)
        name = _required_name(payload)
        key = f"{project_id}/{zone}/{name}"
        if self.deps.store.get(INSTANCE_GROUP_MANAGERS, key) is not None:
            raise AlreadyExists(f"The resource 'instanceGroupManagers/{name}' already exists")
        # The manager is about to create an instance group under this name. Refusing here is
        # what stops it silently taking over — and destroying, on delete — an unmanaged group
        # somebody else owns.
        if self.deps.store.get(INSTANCE_GROUPS, key) is not None:
            raise AlreadyExists(f"The resource 'instanceGroups/{name}' already exists")

        versions = [
            {
                "name": as_str(version, "name"),
                "instanceTemplate": self._template_link(
                    project_id, as_str(version, "instanceTemplate")
                ),
            }
            for version in as_dict_list(payload, "versions")
        ]
        # ``instanceTemplate`` and ``versions`` are alternatives: Terraform sends the latter,
        # gcloud the former, and the API answers with both whichever way it was asked.
        if payload.get("instanceTemplate"):
            template_link = self._template_link(project_id, as_str(payload, "instanceTemplate"))
        elif versions:
            template_link = versions[0]["instanceTemplate"]
        else:
            raise InvalidArgument("Field 'instanceTemplate' or 'versions' is required.")
        # A manager owns an instance group of the same name, and that is what a load-balancer
        # backend points at — so the group is materialised here rather than merely named.
        group = self._new_instance_group(project_id, zone, name)
        group["size"] = as_int(payload, "targetSize")
        group["namedPorts"] = as_dict_list(payload, "namedPorts")
        self.deps.store.put(INSTANCE_GROUPS, key, group)

        manager = {
            "kind": "compute#instanceGroupManager",
            "id": _numeric_id(key),
            "name": name,
            "baseInstanceName": as_str(payload, "baseInstanceName", name),
            "instanceTemplate": template_link,
            "instanceGroup": group["selfLink"],
            "namedPorts": group["namedPorts"],
            "versions": versions or [{"name": "", "instanceTemplate": template_link}],
            "targetSize": as_int(payload, "targetSize"),
            "listManagedInstancesResults": as_str(
                payload, "listManagedInstancesResults", "PAGELESS"
            ),
            "fingerprint": self.deps.ids.next_id()[:11],
            "zone": self._link(project_id, f"zones/{zone}"),
            "creationTimestamp": self.deps.clock.now_rfc3339(),
            "selfLink": self._link(project_id, f"zones/{zone}/instanceGroupManagers/{name}"),
        }
        self.deps.store.put(INSTANCE_GROUP_MANAGERS, key, manager)
        return self._operation(
            project_id, "insert", manager["selfLink"], OperationScope.ZONAL, zone
        )

    def get_instance_group_manager(self, project_id: str, zone: str, name: str) -> dict[str, Any]:
        manager = self.deps.store.get(INSTANCE_GROUP_MANAGERS, f"{project_id}/{zone}/{name}")
        if manager is None:
            raise NotFound(
                f"The resource 'zones/{zone}/instanceGroupManagers/{name}' was not found"
            )
        return manager

    def list_instance_group_managers(self, project_id: str, zone: str) -> list[dict[str, Any]]:
        return [
            item
            for _, item in self.deps.store.scan(INSTANCE_GROUP_MANAGERS, f"{project_id}/{zone}/")
        ]

    def resize_instance_group_manager(
        self, project_id: str, zone: str, name: str, size: int
    ) -> dict[str, Any]:
        manager = self.get_instance_group_manager(project_id, zone, name)
        manager["targetSize"] = size
        self.deps.store.put(INSTANCE_GROUP_MANAGERS, f"{project_id}/{zone}/{name}", manager)
        group = self.get_instance_group(project_id, zone, name)
        group["size"] = size
        self.deps.store.put(INSTANCE_GROUPS, f"{project_id}/{zone}/{name}", group)
        return self._operation(
            project_id, "resize", manager["selfLink"], OperationScope.ZONAL, zone
        )

    def delete_instance_group_manager(
        self, project_id: str, zone: str, name: str
    ) -> dict[str, Any]:
        manager = self.get_instance_group_manager(project_id, zone, name)
        self.deps.store.delete(INSTANCE_GROUP_MANAGERS, f"{project_id}/{zone}/{name}")
        self.deps.store.delete(INSTANCE_GROUPS, f"{project_id}/{zone}/{name}")
        return self._operation(
            project_id, "delete", manager["selfLink"], OperationScope.ZONAL, zone
        )

    # --- operations ---------------------------------------------------------------------
    def get_operation(self, project_id: str, collection: str, name: str) -> dict[str, Any]:
        operation = self.deps.store.get(OPERATIONS, f"{project_id}/{collection}/{name}")
        if operation is None:
            raise NotFound(f"The resource '{collection}/operations/{name}' was not found")
        return operation

    def list_operations(self, project_id: str, collection: str) -> list[dict[str, Any]]:
        return [item for _, item in self.deps.store.scan(OPERATIONS, f"{project_id}/{collection}/")]

    def delete_operation(self, project_id: str, collection: str, name: str) -> None:
        self.get_operation(project_id, collection, name)
        self.deps.store.delete(OPERATIONS, f"{project_id}/{collection}/{name}")

    # --- project ------------------------------------------------------------------------
    def get_project(self, project_id: str) -> dict[str, Any]:
        return {
            "kind": "compute#project",
            "id": _numeric_id(project_id),
            "name": project_id,
            "defaultServiceAccount": self.deps.universe.service_account_email(
                "compute", project_id
            ),
            "commonInstanceMetadata": self.deps.store.get("gce_project_metadata", project_id)
            or {"kind": "compute#metadata", "items": []},
            "xpnProjectStatus": "UNSPECIFIED_XPN_PROJECT_STATUS",
            "selfLink": self._link(project_id, ""),
        }

    def set_common_instance_metadata(
        self, project_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self.deps.store.put("gce_project_metadata", project_id, payload)
        return self._operation(
            project_id,
            "setCommonInstanceMetadata",
            self._link(project_id, ""),
            OperationScope.GLOBAL,
        )

    # --- helpers ------------------------------------------------------------------------
    def _require_zone(self, zone: str) -> None:
        """A zone, specifically.

        ``check_location`` also accepts the region name, and letting the region through
        created instances in a ``zones/u-france-east1`` that does not exist and that
        ``aggregatedList`` could never surface.
        """
        self.deps.parity.check_location(zone)
        if zone not in self.deps.universe.zone_names:
            raise InvalidArgument(
                f"{zone!r} is a region, not a zone. Zones in Cloud de Confiance are "
                f"{', '.join(self.deps.universe.zone_names)}."
            )

    def _require_region(self, region: str) -> None:
        self.deps.parity.check_location(region)
        if region != self.deps.universe.region:
            raise InvalidArgument(
                f"{region!r} is not a region. Cloud de Confiance has one region: "
                f"{self.deps.universe.region}."
            )

    def _require_network(self, project_id: str, network: str) -> None:
        """No default network exists on S3NS, so an unresolvable reference is a parity issue."""
        if not network:
            raise InvalidArgument("Field 'network' is required.")
        exists = self.deps.store.get(NETWORKS, f"{project_id}/{_short(network)}") is not None
        self.deps.parity.check_network_exists(exists, network)

    def _scan(self, collection: str, project_id: str) -> list[dict[str, Any]]:
        return [item for _, item in self.deps.store.scan(collection, f"{project_id}/")]

    def _link(self, project_id: str, path: str) -> str:
        base = f"/compute/v1/projects/{project_id}"
        return self.deps.link_for("compute", f"{base}/{path}" if path else base)

    def _machine_type_resource(
        self, project_id: str, zone: str, machine: machines.MachineType
    ) -> dict[str, Any]:
        resource = {
            "kind": "compute#machineType",
            "id": _numeric_id(machine.name),
            "name": machine.name,
            "description": machine.description,
            "guestCpus": machine.guest_cpus,
            "memoryMb": machine.memory_mb,
            "zone": zone,
            "selfLink": self._link(project_id, f"zones/{zone}/machineTypes/{machine.name}"),
        }
        if machine.supports_accelerators:
            resource["accelerators"] = [
                {
                    "guestAcceleratorType": machine.accelerator_type,
                    "guestAcceleratorCount": machine.accelerator_count,
                }
            ]
        return resource

    def _disk_type_resource(
        self, project_id: str, zone: str, disk: machines.DiskType
    ) -> dict[str, Any]:
        return {
            "kind": "compute#diskType",
            "id": _numeric_id(disk.name),
            "name": disk.name,
            "description": disk.description,
            "validDiskSize": f"{disk.minimum_size_gb}GB-{disk.maximum_size_gb}GB",
            "defaultDiskSizeGb": str(disk.default_size_gb),
            "zone": self._link(project_id, f"zones/{zone}"),
            "selfLink": self._link(project_id, f"zones/{zone}/diskTypes/{disk.name}"),
        }

    def _image_resource(self, family: machines.ImageFamily, project_id: str) -> dict[str, Any]:
        project = family.project_as_requested(project_id)
        return {
            "kind": "compute#image",
            "id": _numeric_id(family.name),
            "name": family.name,
            "family": family.family,
            "description": family.description,
            "architecture": family.architecture,
            "diskSizeGb": "10",
            "status": "READY",
            "selfLink": self.deps.link_for(
                "compute", f"/compute/v1/projects/{project}/global/images/{family.name}"
            ),
        }

    def _resolve_source_image(self, project_id: str, reference: str) -> str:
        """Resolve an image family to the image it points at, as Compute Engine does.

        A disk created from ``…/global/images/family/debian-12`` reports the concrete image
        the family resolved to, never the family path. The Terraform provider compares the
        answer against the ``debian-cloud/debian-12`` in the configuration, and only the
        resolved form matches — the family path reads as a change forcing replacement.
        """
        if "/family/" not in reference:
            return reference
        return self.get_image_from_family(_project_of(reference, project_id), _short(reference))[
            "selfLink"
        ]

    def _create_disk(
        self, project_id: str, zone: str, payload: dict[str, Any], name: str
    ) -> dict[str, Any]:
        # `initializeParams.diskName` reaches here straight off the wire. Unvalidated it
        # went into the disk's selfLink, and a name of "../../<other-project>/..." produced
        # a link that normalises into another project's namespace.
        validate_gce_name("disk", name)
        disk_type_name = _short(as_str(payload, "type", machines.HYPERDISK_BALANCED.name))
        self.deps.parity.check_disk_type(disk_type_name)

        key = f"{project_id}/{zone}/{name}"
        if self.deps.store.get(DISKS, key) is not None:
            raise AlreadyExists(f"The resource 'disks/{name}' already exists")

        disk = {
            "kind": "compute#disk",
            "id": _numeric_id(key),
            "name": name,
            "sizeGb": str(self._validated_disk_size(payload, disk_type_name)),
            "type": self._link(project_id, f"zones/{zone}/diskTypes/{disk_type_name}"),
            "zone": self._link(project_id, f"zones/{zone}"),
            "status": "READY",
            "sourceImage": self._resolve_source_image(project_id, as_str(payload, "sourceImage")),
            "labels": as_dict(payload, "labels"),
            "users": [],
            "creationTimestamp": self.deps.clock.now_rfc3339(),
            "selfLink": self._link(project_id, f"zones/{zone}/disks/{name}"),
        }
        self.deps.store.put(DISKS, key, disk)
        return disk

    def _validated_disk_size(self, payload: dict[str, Any], disk_type_name: str) -> int:
        """Enforce the bounds the diskTypes endpoint advertises, rather than only printing them."""
        size = as_int(payload, "sizeGb", DEFAULT_BOOT_DISK_GB)
        disk_type = machines.disk_type(disk_type_name) or machines.HYPERDISK_BALANCED
        if not disk_type.minimum_size_gb <= size <= disk_type.maximum_size_gb:
            raise InvalidArgument(
                f"Invalid disk size {size} GB for {disk_type.name!r}: valid sizes are "
                f"{disk_type.minimum_size_gb}GB-{disk_type.maximum_size_gb}GB."
            )
        return size

    def _validate_instance_disks(
        self, project_id: str, zone: str, payload: dict[str, Any], instance_name: str
    ) -> None:
        """Check every attached disk before creating any of them."""
        for index, entry in enumerate(as_dict_list(payload, "disks")):
            source = as_str(entry, "source")
            if source:
                self.get_disk(project_id, zone, _short(source))
                continue
            initialize = as_dict(entry, "initializeParams")
            disk_name = as_str(initialize, "diskName") or _generated_disk_name(instance_name, index)
            validate_gce_name("disk", disk_name)
            disk_type_name = _short(
                as_str(initialize, "diskType", machines.HYPERDISK_BALANCED.name)
            )
            self.deps.parity.check_disk_type(disk_type_name)
            self._validated_disk_size(
                {"sizeGb": initialize.get("diskSizeGb", DEFAULT_BOOT_DISK_GB)}, disk_type_name
            )
            if self.deps.store.get(DISKS, f"{project_id}/{zone}/{disk_name}") is not None:
                raise AlreadyExists(f"The resource 'disks/{disk_name}' already exists")

    def _build_instance_disks(
        self, project_id: str, zone: str, payload: dict[str, Any], instance_name: str
    ) -> list[dict[str, Any]]:
        """Materialise every attached disk as a real ``disks`` resource.

        Terraform reads ``disks.list`` after creating an instance; if the boot disk existed
        only inside the instance document the two views would disagree and the plan would
        show drift.
        """
        attached: list[dict[str, Any]] = []
        for index, entry in enumerate(as_dict_list(payload, "disks")):
            initialize = as_dict(entry, "initializeParams")
            source = as_str(entry, "source")
            if source:
                disk = self.get_disk(project_id, zone, _short(source))
            else:
                disk = self._create_disk(
                    project_id,
                    zone,
                    {
                        "sizeGb": initialize.get("diskSizeGb", DEFAULT_BOOT_DISK_GB),
                        "type": as_str(initialize, "diskType", machines.HYPERDISK_BALANCED.name),
                        "sourceImage": as_str(initialize, "sourceImage"),
                        "labels": as_dict(initialize, "labels"),
                    },
                    as_str(initialize, "diskName") or _generated_disk_name(instance_name, index),
                )
            attached.append(
                {
                    "kind": "compute#attachedDisk",
                    "type": as_str(entry, "type", "PERSISTENT"),
                    "mode": as_str(entry, "mode", "READ_WRITE"),
                    "source": disk["selfLink"],
                    "deviceName": as_str(entry, "deviceName", disk["name"]),
                    "index": index,
                    "boot": as_bool(entry, "boot", index == 0),
                    "autoDelete": as_bool(entry, "autoDelete", True),
                    "diskSizeGb": disk["sizeGb"],
                }
            )
        return attached

    def _build_network_interfaces(
        self, project_id: str, zone: str, payload: dict[str, Any], key: str
    ) -> list[dict[str, Any]]:
        del zone
        interfaces = as_dict_list(payload, "networkInterfaces") or [{"network": "default"}]
        built: list[dict[str, Any]] = []
        for index, requested in enumerate(interfaces):
            network = as_str(requested, "network") or "default"
            self._require_network(project_id, network)
            subnetwork = as_str(requested, "subnetwork")
            cidr = DEFAULT_SUBNET_RANGE
            if subnetwork:
                cidr = self.get_subnetwork(
                    project_id, self.deps.universe.region, _short(subnetwork)
                )["ipCidrRange"]
            taken = self._addresses_in_use(project_id)

            interface: dict[str, Any] = {
                "kind": "compute#networkInterface",
                "name": f"nic{index}",
                "network": self._link(project_id, f"global/networks/{_short(network)}"),
                "networkIP": _allocate_internal_ip(cidr, f"{key}/{index}", taken),
                "stackType": "IPV4_ONLY",
            }
            if subnetwork:
                interface["subnetwork"] = self._link(
                    project_id,
                    f"regions/{self.deps.universe.region}/subnetworks/{_short(subnetwork)}",
                )
            access_configs = as_dict_list(requested, "accessConfigs")
            if access_configs:
                interface["accessConfigs"] = [
                    {
                        "kind": "compute#accessConfig",
                        "type": as_str(config, "type", "ONE_TO_ONE_NAT"),
                        "name": as_str(config, "name", "External NAT"),
                        "natIP": as_str(config, "natIP")
                        or self._allocate_external_ip(f"{key}/{index}"),
                        "networkTier": as_str(config, "networkTier", "PREMIUM"),
                    }
                    for config in access_configs
                ]
            built.append(interface)
        return built

    def _addresses_in_use(self, project_id: str) -> set[str]:
        return {
            interface["networkIP"]
            for zone in self.deps.universe.zone_names
            for instance in self.list_instances(project_id, zone)
            for interface in instance["networkInterfaces"]
        }

    def _mark_disks_in_use(
        self, project_id: str, zone: str, attached: Iterable[dict[str, Any]], instance_link: str
    ) -> None:
        for entry in attached:
            name = _short(entry["source"])
            disk = self.deps.store.get(DISKS, f"{project_id}/{zone}/{name}")
            if disk is None:
                continue
            if instance_link not in disk["users"]:
                disk["users"].append(instance_link)
            self.deps.store.put(DISKS, f"{project_id}/{zone}/{name}", disk)

    def _release_disk(self, project_id: str, zone: str, name: str, instance_link: str) -> None:
        """Drop one instance's claim, not everyone's.

        Clearing the whole list let a detach on one instance make a disk deletable while
        another instance still referenced it, leaving a dangling `source` behind.
        """
        disk = self.deps.store.get(DISKS, f"{project_id}/{zone}/{name}")
        if disk is None:
            return
        disk["users"] = [user for user in disk["users"] if user != instance_link]
        self.deps.store.put(DISKS, f"{project_id}/{zone}/{name}", disk)

    def _allocate_external_ip(self, seed: str) -> str:
        return synthetic_address(EPHEMERAL_IP_PREFIX, seed)

    def _operation(
        self,
        project_id: str,
        operation_type: str,
        target_link: str,
        scope: OperationScope,
        location: str = "",
        target_id: str = "",
    ) -> dict[str, Any]:
        """``target_id`` is the created resource's own id where a caller knows it.

        Compute Engine answers with the resource id, and the provider reads instance templates
        back by exactly that number rather than by the name it sent.
        """
        name = self.deps.ids.next_id("operation-")
        target = OperationTarget(
            scope=scope,
            location=location or self.deps.universe.region,
            project_id=project_id,
            operation_type=operation_type,
            target_link=target_link,
            target_id=target_id or _numeric_id(target_link),
        )
        collection = target.collection_path
        operation = compute_operation(
            target=target,
            name=name,
            self_link=self._link(project_id, f"{collection}/operations/{name}"),
            started_at=self.deps.clock.now_rfc3339(),
            user=OPERATION_USER,
        )
        if scope is not OperationScope.GLOBAL:
            operation[scope.value] = self._link(project_id, collection)
        self.deps.store.put(OPERATIONS, f"{project_id}/{collection}/{name}", operation)
        return operation


def _required_name(payload: dict[str, Any]) -> str:
    name = as_str(payload, "name")
    if not name:
        raise InvalidArgument("Field 'name' is required.")
    return validate_gce_name("resource", name)


def _generated_disk_name(instance_name: str, index: int) -> str:
    return instance_name if index == 0 else f"{instance_name}-disk-{index}"


def _scheduling(requested: dict[str, Any]) -> dict[str, Any]:
    """Fill the scheduling defaults Compute Engine applies to the requested provisioning model.

    A Spot VM cannot live-migrate or restart itself, so it defaults to ``TERMINATE`` and no
    automatic restart; a standard VM migrates and restarts.
    """
    spot = str(requested.get("provisioningModel") or "").upper() == "SPOT"
    return {
        "automaticRestart": not spot,
        "onHostMaintenance": "TERMINATE" if spot else "MIGRATE",
        "provisioningModel": "STANDARD",
        **requested,
    }


def _require_spot_terminates(scheduling: dict[str, Any]) -> None:
    """Compute Engine refuses a Spot VM that asks to live-migrate or to restart itself."""
    if str(scheduling.get("provisioningModel") or "").upper() != "SPOT":
        return
    if str(scheduling.get("onHostMaintenance") or "TERMINATE").upper() != "TERMINATE":
        raise InvalidArgument(
            "Invalid value for field 'scheduling.onHostMaintenance': Spot VMs must use "
            "'TERMINATE'."
        )
    if scheduling.get("automaticRestart"):
        raise InvalidArgument(
            "Invalid value for field 'scheduling.automaticRestart': Spot VMs cannot restart "
            "automatically."
        )


def _project_of(reference: str, fallback: str) -> str:
    """The project a cross-project resource URL names — public images live in their own."""
    segments = reference.strip("/").split("/")
    if "projects" in segments:
        index = segments.index("projects")
        if index + 1 < len(segments):
            return segments[index + 1]
    return fallback


def _first_host(cidr: str) -> str:
    gateway = next(parse_cidr(cidr).hosts(), None)
    if gateway is None:
        raise InvalidArgument(
            f"Invalid IP CIDR range {cidr!r}: too small to hold a gateway address."
        )
    return str(gateway)


def _allocate_internal_ip(cidr: str, seed: str, taken: set[str]) -> str:
    """First free address in the subnet, probed from a deterministic starting point.

    Deterministic alone is not enough: a weak hash gave two instances in the same /24 the
    same address, which real Compute Engine never does. The seed keeps a re-created instance
    on its old address when that address is still free, and `taken` guarantees uniqueness.
    """
    network = parse_cidr(cidr)
    hosts = list(network.hosts())[:_MAX_SUBNET_PROBE]
    if not hosts:
        raise InvalidArgument(
            f"Subnetwork range {cidr!r} has no usable host addresses; "
            "use a prefix of /29 or larger."
        )
    start = int(_numeric_id(seed)) % len(hosts)
    for step in range(len(hosts)):
        candidate = str(hosts[(start + step) % len(hosts)])
        if candidate not in taken:
            return candidate
    raise FailedPrecondition(f"Subnetwork range {cidr!r} has no free addresses left.")


def parse_cidr(cidr: str) -> ipaddress.IPv4Network | ipaddress.IPv6Network:
    """Validate a client-supplied CIDR, so a typo is a 400 rather than a 500."""
    try:
        return ipaddress.ip_network(cidr, strict=False)
    except ValueError as error:
        raise InvalidArgument(f"Invalid IP CIDR range {cidr!r}: {error}") from error


def _architecture_of(family: str) -> str | None:
    """Google names Arm image families with an ``-arm64`` suffix."""
    return machines.ARCHITECTURE_ARM if family.endswith(("-arm64", "-arm")) else None
