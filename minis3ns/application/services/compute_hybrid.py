"""Cloud Router, Cloud NAT, Cloud VPN and Cloud Interconnect — also Compute Engine.

Four more S3NS catalog products with no endpoint of their own. Cloud NAT is not even a
resource: it is the ``nats[]`` block inside a Cloud Router, which is exactly the shape that
trips people up, so it is modelled that way here rather than as a collection.

Cloud de Confiance offers Dedicated and Partner Interconnect — Cross-Cloud Interconnect is not
available — and there is no Standard network tier for a VPN gateway to sit behind.
https://documentation.s3ns.fr/network-connectivity/docs/interconnect/tpc-differences
"""

from __future__ import annotations

from typing import Any, Callable

from ...domain.errors import AlreadyExists, InvalidArgument, NotFound
from ...domain.names import numeric_id, short_name, synthetic_address, validate_gce_name
from ...domain.operation import OperationScope
from ..payload import as_dict_list, as_int, as_list, as_str
from .base import ServiceDeps

ROUTERS = "gce_routers"
VPN_GATEWAYS = "gce_vpn_gateways"
EXTERNAL_VPN_GATEWAYS = "gce_external_vpn_gateways"
VPN_TUNNELS = "gce_vpn_tunnels"
INTERCONNECTS = "gce_interconnects"
INTERCONNECT_ATTACHMENTS = "gce_interconnect_attachments"

DEFAULT_ASN = 64512
VPN_INTERFACES = 2
"""An HA VPN gateway always has two interfaces, one per zone."""

VPN_IP_PREFIX = "35.242"


class HybridConnectivityMixin:
    """Cloud Router (with NAT), Cloud VPN and Cloud Interconnect resources.

    Like :class:`~minis3ns.application.services.compute_lb.LoadBalancingMixin`, this leans on
    the helpers ``ComputeService`` already defines.
    """

    deps: ServiceDeps

    _require_region: Callable[[str], None]
    _require_network: Callable[[str, str], None]
    _link: Callable[..., str]
    _operation: Callable[..., dict[str, Any]]

    # --- Cloud Router and Cloud NAT -----------------------------------------------------

    def insert_router(
        self, project_id: str, region: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self._require_region(region)
        name = _required_name(payload)
        network = as_str(payload, "network")
        self._require_network(project_id, network)
        key = f"{project_id}/{region}/{name}"
        if self.deps.store.get(ROUTERS, key) is not None:
            raise AlreadyExists(f"The resource 'routers/{name}' already exists")

        router = {
            "kind": "compute#router",
            "name": name,
            "description": as_str(payload, "description"),
            "network": self._link(project_id, f"global/networks/{short_name(network)}"),
            "bgp": self._bgp(payload),
            "interfaces": as_dict_list(payload, "interfaces"),
            "bgpPeers": [self._bgp_peer(peer) for peer in as_dict_list(payload, "bgpPeers")],
            "nats": [self._nat(nat, project_id, region) for nat in as_dict_list(payload, "nats")],
            "encryptedInterconnectRouter": False,
            "id": numeric_id(key),
            "creationTimestamp": self.deps.clock.now_rfc3339(),
            "region": self._link(project_id, f"regions/{region}"),
            "selfLink": self._link(project_id, f"regions/{region}/routers/{name}"),
        }
        self.deps.store.put(ROUTERS, key, router)
        return self._operation(
            project_id, "insert", router["selfLink"], OperationScope.REGIONAL, region
        )

    def get_router(self, project_id: str, region: str, name: str) -> dict[str, Any]:
        self._require_region(region)
        router = self.deps.store.get(ROUTERS, f"{project_id}/{region}/{name}")
        if router is None:
            raise NotFound(f"The resource 'routers/{name}' was not found")
        return router

    def list_routers(self, project_id: str, region: str) -> list[dict[str, Any]]:
        self._require_region(region)
        return [router for _, router in self.deps.store.scan(ROUTERS, f"{project_id}/{region}/")]

    def patch_router(
        self, project_id: str, region: str, name: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        router = self.get_router(project_id, region, name)
        if "description" in payload:
            router["description"] = as_str(payload, "description")
        if "bgp" in payload:
            router["bgp"] = self._bgp(payload)
        if "interfaces" in payload:
            router["interfaces"] = as_dict_list(payload, "interfaces")
        if "bgpPeers" in payload:
            router["bgpPeers"] = [
                self._bgp_peer(peer) for peer in as_dict_list(payload, "bgpPeers")
            ]
        if "nats" in payload:
            router["nats"] = [
                self._nat(nat, project_id, region) for nat in as_dict_list(payload, "nats")
            ]
        self.deps.store.put(ROUTERS, f"{project_id}/{region}/{name}", router)
        return self._operation(
            project_id, "patch", router["selfLink"], OperationScope.REGIONAL, region
        )

    def delete_router(self, project_id: str, region: str, name: str) -> dict[str, Any]:
        router = self.get_router(project_id, region, name)
        self.deps.store.delete(ROUTERS, f"{project_id}/{region}/{name}")
        return self._operation(
            project_id, "delete", router["selfLink"], OperationScope.REGIONAL, region
        )

    def get_router_status(self, project_id: str, region: str, name: str) -> dict[str, Any]:
        """``getRouterStatus`` is what a client polls to see whether BGP came up.

        Nothing peers here, so the sessions are reported as established with no learned
        routes — honest for a control-plane emulator, and enough for the Terraform read.
        """
        router = self.get_router(project_id, region, name)
        return {
            "kind": "compute#routerStatusResponse",
            "result": {
                "network": router["network"],
                "bestRoutes": [],
                "bestRoutesForRouter": [],
                "bgpPeerStatus": [
                    {
                        "name": peer["name"],
                        "state": "Established",
                        "status": "UP",
                        "ipAddress": peer.get("ipAddress", ""),
                        "peerIpAddress": peer.get("peerIpAddress", ""),
                        "numLearnedRoutes": 0,
                        "uptime": "0",
                    }
                    for peer in router["bgpPeers"]
                ],
                "natStatus": [
                    {
                        "name": nat["name"],
                        "autoAllocatedNatIps": nat.get("natIps", []),
                        "numVmEndpointsWithNatMappings": 0,
                    }
                    for nat in router["nats"]
                ],
            },
        }

    # --- Cloud VPN ----------------------------------------------------------------------

    def insert_vpn_gateway(
        self, project_id: str, region: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self._require_region(region)
        name = _required_name(payload)
        network = as_str(payload, "network")
        self._require_network(project_id, network)
        key = f"{project_id}/{region}/{name}"
        if self.deps.store.get(VPN_GATEWAYS, key) is not None:
            raise AlreadyExists(f"The resource 'vpnGateways/{name}' already exists")

        gateway = {
            "kind": "compute#vpnGateway",
            "name": name,
            "description": as_str(payload, "description"),
            "network": self._link(project_id, f"global/networks/{short_name(network)}"),
            "stackType": as_str(payload, "stackType", "IPV4_ONLY"),
            "vpnInterfaces": [
                {
                    "id": index,
                    "ipAddress": synthetic_address(VPN_IP_PREFIX, f"{key}/{index}"),
                    "interconnectAttachment": "",
                }
                for index in range(VPN_INTERFACES)
            ],
            "labelFingerprint": self.deps.ids.next_id()[:11],
            "id": numeric_id(key),
            "creationTimestamp": self.deps.clock.now_rfc3339(),
            "region": self._link(project_id, f"regions/{region}"),
            "selfLink": self._link(project_id, f"regions/{region}/vpnGateways/{name}"),
        }
        self.deps.store.put(VPN_GATEWAYS, key, gateway)
        return self._operation(
            project_id, "insert", gateway["selfLink"], OperationScope.REGIONAL, region
        )

    def get_vpn_gateway(self, project_id: str, region: str, name: str) -> dict[str, Any]:
        self._require_region(region)
        gateway = self.deps.store.get(VPN_GATEWAYS, f"{project_id}/{region}/{name}")
        if gateway is None:
            raise NotFound(f"The resource 'vpnGateways/{name}' was not found")
        return gateway

    def list_vpn_gateways(self, project_id: str, region: str) -> list[dict[str, Any]]:
        self._require_region(region)
        return [
            gateway for _, gateway in self.deps.store.scan(VPN_GATEWAYS, f"{project_id}/{region}/")
        ]

    def delete_vpn_gateway(self, project_id: str, region: str, name: str) -> dict[str, Any]:
        gateway = self.get_vpn_gateway(project_id, region, name)
        self.deps.store.delete(VPN_GATEWAYS, f"{project_id}/{region}/{name}")
        return self._operation(
            project_id, "delete", gateway["selfLink"], OperationScope.REGIONAL, region
        )

    def insert_external_vpn_gateway(
        self, project_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        name = _required_name(payload)
        key = f"{project_id}/{name}"
        if self.deps.store.get(EXTERNAL_VPN_GATEWAYS, key) is not None:
            raise AlreadyExists(f"The resource 'externalVpnGateways/{name}' already exists")
        interfaces = as_dict_list(payload, "interfaces")
        gateway = {
            "kind": "compute#externalVpnGateway",
            "name": name,
            "description": as_str(payload, "description"),
            "redundancyType": as_str(payload, "redundancyType", "SINGLE_IP_INTERNALLY_REDUNDANT"),
            "interfaces": [
                {"id": as_int(interface, "id"), "ipAddress": as_str(interface, "ipAddress")}
                for interface in interfaces
            ],
            "labelFingerprint": self.deps.ids.next_id()[:11],
            "id": numeric_id(key),
            "creationTimestamp": self.deps.clock.now_rfc3339(),
            "selfLink": self._link(project_id, f"global/externalVpnGateways/{name}"),
        }
        self.deps.store.put(EXTERNAL_VPN_GATEWAYS, key, gateway)
        return self._operation(project_id, "insert", gateway["selfLink"], OperationScope.GLOBAL)

    def get_external_vpn_gateway(self, project_id: str, name: str) -> dict[str, Any]:
        gateway = self.deps.store.get(EXTERNAL_VPN_GATEWAYS, f"{project_id}/{name}")
        if gateway is None:
            raise NotFound(f"The resource 'externalVpnGateways/{name}' was not found")
        return gateway

    def list_external_vpn_gateways(self, project_id: str) -> list[dict[str, Any]]:
        return [
            gateway for _, gateway in self.deps.store.scan(EXTERNAL_VPN_GATEWAYS, f"{project_id}/")
        ]

    def delete_external_vpn_gateway(self, project_id: str, name: str) -> dict[str, Any]:
        gateway = self.get_external_vpn_gateway(project_id, name)
        self.deps.store.delete(EXTERNAL_VPN_GATEWAYS, f"{project_id}/{name}")
        return self._operation(project_id, "delete", gateway["selfLink"], OperationScope.GLOBAL)

    def insert_vpn_tunnel(
        self, project_id: str, region: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self._require_region(region)
        name = _required_name(payload)
        key = f"{project_id}/{region}/{name}"
        if self.deps.store.get(VPN_TUNNELS, key) is not None:
            raise AlreadyExists(f"The resource 'vpnTunnels/{name}' already exists")
        if not as_str(payload, "sharedSecret"):
            raise InvalidArgument("Field 'sharedSecret' is required.")

        tunnel = {
            "kind": "compute#vpnTunnel",
            "name": name,
            "description": as_str(payload, "description"),
            "vpnGateway": as_str(payload, "vpnGateway"),
            "vpnGatewayInterface": as_int(payload, "vpnGatewayInterface"),
            "peerExternalGateway": as_str(payload, "peerExternalGateway"),
            "peerExternalGatewayInterface": as_int(payload, "peerExternalGatewayInterface"),
            "peerGcpGateway": as_str(payload, "peerGcpGateway"),
            "peerIp": as_str(payload, "peerIp"),
            "router": as_str(payload, "router"),
            "ikeVersion": as_int(payload, "ikeVersion", 2),
            # The secret itself is never echoed back; the real API returns only its hash.
            "sharedSecretHash": numeric_id(as_str(payload, "sharedSecret"))[:16],
            "localTrafficSelector": as_list(payload, "localTrafficSelector", ["0.0.0.0/0"]),
            "remoteTrafficSelector": as_list(payload, "remoteTrafficSelector", ["0.0.0.0/0"]),
            # Nothing negotiates IKE here, so the tunnel is reported established rather than
            # left in a transient state the Terraform provider would wait on forever.
            "status": "ESTABLISHED",
            "detailedStatus": "Tunnel is up and running (emulated).",
            "id": numeric_id(key),
            "creationTimestamp": self.deps.clock.now_rfc3339(),
            "region": self._link(project_id, f"regions/{region}"),
            "selfLink": self._link(project_id, f"regions/{region}/vpnTunnels/{name}"),
        }
        self.deps.store.put(VPN_TUNNELS, key, tunnel)
        return self._operation(
            project_id, "insert", tunnel["selfLink"], OperationScope.REGIONAL, region
        )

    def get_vpn_tunnel(self, project_id: str, region: str, name: str) -> dict[str, Any]:
        self._require_region(region)
        tunnel = self.deps.store.get(VPN_TUNNELS, f"{project_id}/{region}/{name}")
        if tunnel is None:
            raise NotFound(f"The resource 'vpnTunnels/{name}' was not found")
        return tunnel

    def list_vpn_tunnels(self, project_id: str, region: str) -> list[dict[str, Any]]:
        self._require_region(region)
        return [
            tunnel for _, tunnel in self.deps.store.scan(VPN_TUNNELS, f"{project_id}/{region}/")
        ]

    def delete_vpn_tunnel(self, project_id: str, region: str, name: str) -> dict[str, Any]:
        tunnel = self.get_vpn_tunnel(project_id, region, name)
        self.deps.store.delete(VPN_TUNNELS, f"{project_id}/{region}/{name}")
        return self._operation(
            project_id, "delete", tunnel["selfLink"], OperationScope.REGIONAL, region
        )

    # --- Cloud Interconnect -------------------------------------------------------------

    def insert_interconnect(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        interconnect_type = as_str(payload, "interconnectType", "DEDICATED")
        _require_customer_interconnect_type(interconnect_type)
        self.deps.parity.check_interconnect_type(interconnect_type)
        self.deps.parity.check_cross_cloud_interconnect(as_str(payload, "remoteLocation") or None)
        name = _required_name(payload)
        key = f"{project_id}/{name}"
        if self.deps.store.get(INTERCONNECTS, key) is not None:
            raise AlreadyExists(f"The resource 'interconnects/{name}' already exists")

        interconnect = {
            "kind": "compute#interconnect",
            "name": name,
            "description": as_str(payload, "description"),
            "interconnectType": interconnect_type,
            "linkType": as_str(payload, "linkType", "LINK_TYPE_ETHERNET_10G_LR"),
            "location": as_str(payload, "location"),
            "requestedLinkCount": as_int(payload, "requestedLinkCount", 1),
            "provisionedLinkCount": as_int(payload, "requestedLinkCount", 1),
            "adminEnabled": payload.get("adminEnabled", True),
            "customerName": as_str(payload, "customerName"),
            "operationalStatus": "OS_ACTIVE",
            "state": "ACTIVE",
            "interconnectAttachments": [],
            "id": numeric_id(key),
            "creationTimestamp": self.deps.clock.now_rfc3339(),
            "selfLink": self._link(project_id, f"global/interconnects/{name}"),
        }
        self.deps.store.put(INTERCONNECTS, key, interconnect)
        return self._operation(
            project_id, "insert", interconnect["selfLink"], OperationScope.GLOBAL
        )

    def get_interconnect(self, project_id: str, name: str) -> dict[str, Any]:
        interconnect = self.deps.store.get(INTERCONNECTS, f"{project_id}/{name}")
        if interconnect is None:
            raise NotFound(f"The resource 'interconnects/{name}' was not found")
        return interconnect

    def list_interconnects(self, project_id: str) -> list[dict[str, Any]]:
        return [item for _, item in self.deps.store.scan(INTERCONNECTS, f"{project_id}/")]

    def delete_interconnect(self, project_id: str, name: str) -> dict[str, Any]:
        interconnect = self.get_interconnect(project_id, name)
        self.deps.store.delete(INTERCONNECTS, f"{project_id}/{name}")
        return self._operation(
            project_id, "delete", interconnect["selfLink"], OperationScope.GLOBAL
        )

    def insert_interconnect_attachment(
        self, project_id: str, region: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self._require_region(region)
        self.deps.parity.check_interconnect_type(as_str(payload, "type") or None)
        name = _required_name(payload)
        key = f"{project_id}/{region}/{name}"
        if self.deps.store.get(INTERCONNECT_ATTACHMENTS, key) is not None:
            raise AlreadyExists(f"The resource 'interconnectAttachments/{name}' already exists")

        attachment = {
            "kind": "compute#interconnectAttachment",
            "name": name,
            "description": as_str(payload, "description"),
            "type": as_str(payload, "type", "DEDICATED"),
            "interconnect": as_str(payload, "interconnect"),
            "edgeAvailabilityDomain": as_str(payload, "edgeAvailabilityDomain"),
            "router": as_str(payload, "router"),
            "vlanTag8021q": as_int(payload, "vlanTag8021q", 1000),
            "bandwidth": as_str(payload, "bandwidth", "BPS_10G"),
            "adminEnabled": payload.get("adminEnabled", True),
            "encryption": as_str(payload, "encryption", "NONE"),
            "stackType": as_str(payload, "stackType", "IPV4_ONLY"),
            "cloudRouterIpAddress": f"{synthetic_address('169.254', key)}/29",
            "customerRouterIpAddress": f"{synthetic_address('169.254', f'{key}/peer')}/29",
            "state": "ACTIVE",
            "operationalStatus": "OS_ACTIVE",
            "pairingKey": self.deps.ids.next_id(),
            "id": numeric_id(key),
            "creationTimestamp": self.deps.clock.now_rfc3339(),
            "region": self._link(project_id, f"regions/{region}"),
            "selfLink": self._link(project_id, f"regions/{region}/interconnectAttachments/{name}"),
        }
        self.deps.store.put(INTERCONNECT_ATTACHMENTS, key, attachment)
        return self._operation(
            project_id, "insert", attachment["selfLink"], OperationScope.REGIONAL, region
        )

    def get_interconnect_attachment(
        self, project_id: str, region: str, name: str
    ) -> dict[str, Any]:
        self._require_region(region)
        attachment = self.deps.store.get(INTERCONNECT_ATTACHMENTS, f"{project_id}/{region}/{name}")
        if attachment is None:
            raise NotFound(f"The resource 'interconnectAttachments/{name}' was not found")
        return attachment

    def list_interconnect_attachments(self, project_id: str, region: str) -> list[dict[str, Any]]:
        self._require_region(region)
        return [
            attachment
            for _, attachment in self.deps.store.scan(
                INTERCONNECT_ATTACHMENTS, f"{project_id}/{region}/"
            )
        ]

    def delete_interconnect_attachment(
        self, project_id: str, region: str, name: str
    ) -> dict[str, Any]:
        attachment = self.get_interconnect_attachment(project_id, region, name)
        self.deps.store.delete(INTERCONNECT_ATTACHMENTS, f"{project_id}/{region}/{name}")
        return self._operation(
            project_id, "delete", attachment["selfLink"], OperationScope.REGIONAL, region
        )

    # --- helpers ------------------------------------------------------------------------

    def _bgp(self, payload: dict[str, Any]) -> dict[str, Any]:
        bgp = payload.get("bgp") or {}
        if not isinstance(bgp, dict):
            raise InvalidArgument("Field 'bgp' must be an object.")
        return {
            "asn": as_int(bgp, "asn", DEFAULT_ASN),
            "advertiseMode": as_str(bgp, "advertiseMode", "DEFAULT"),
            "advertisedGroups": as_list(bgp, "advertisedGroups"),
            "advertisedIpRanges": as_dict_list(bgp, "advertisedIpRanges"),
            "keepaliveInterval": as_int(bgp, "keepaliveInterval", 20),
        }

    def _bgp_peer(self, peer: dict[str, Any]) -> dict[str, Any]:
        return {
            "name": as_str(peer, "name"),
            "interfaceName": as_str(peer, "interfaceName"),
            "ipAddress": as_str(peer, "ipAddress"),
            "peerIpAddress": as_str(peer, "peerIpAddress"),
            "peerAsn": as_int(peer, "peerAsn"),
            "advertisedRoutePriority": as_int(peer, "advertisedRoutePriority"),
            "advertiseMode": as_str(peer, "advertiseMode", "DEFAULT"),
            "enable": as_str(peer, "enable", "TRUE"),
            "managementType": "USER_DEFINED",
        }

    def _nat(self, nat: dict[str, Any], project_id: str, region: str) -> dict[str, Any]:
        """Cloud NAT, which is a block inside a router rather than a resource of its own."""
        name = as_str(nat, "name")
        if not name:
            raise InvalidArgument("Field 'nats[].name' is required.")
        allocate = as_str(nat, "natIpAllocateOption", "AUTO_ONLY").upper()
        natted_ips = as_list(nat, "natIps")
        if allocate == "MANUAL_ONLY" and not natted_ips:
            raise InvalidArgument(
                f"NAT {name!r} uses MANUAL_ONLY allocation, so 'natIps' must list at least one "
                "reserved address."
            )
        result = {
            "name": name,
            # Omitting 'type' made the provider plan a destroy-and-create on every run: it
            # defaults to PUBLIC and read the missing value as a change that forces
            # replacement.
            "type": as_str(nat, "type", "PUBLIC"),
            "natIpAllocateOption": allocate,
            "natIps": natted_ips or [synthetic_address("34.118", f"{project_id}/{region}/{name}")],
            "sourceSubnetworkIpRangesToNat": as_str(
                nat, "sourceSubnetworkIpRangesToNat", "ALL_SUBNETWORKS_ALL_IP_RANGES"
            ),
            "subnetworks": as_dict_list(nat, "subnetworks"),
            "minPortsPerVm": as_int(nat, "minPortsPerVm", 64),
            "udpIdleTimeoutSec": as_int(nat, "udpIdleTimeoutSec", 30),
            "tcpEstablishedIdleTimeoutSec": as_int(nat, "tcpEstablishedIdleTimeoutSec", 1200),
            "tcpTransitoryIdleTimeoutSec": as_int(nat, "tcpTransitoryIdleTimeoutSec", 30),
            "icmpIdleTimeoutSec": as_int(nat, "icmpIdleTimeoutSec", 30),
            "enableEndpointIndependentMapping": bool(nat.get("enableEndpointIndependentMapping")),
        }
        # Same reason as 'type', in the opposite direction: a logConfig block the configuration
        # never declared reads back as one the provider has to remove.
        if nat.get("logConfig"):
            result["logConfig"] = nat["logConfig"]
        return result


def _required_name(payload: dict[str, Any]) -> str:
    name = as_str(payload, "name")
    if not name:
        raise InvalidArgument("Field 'name' is required.")
    return validate_gce_name("resource", name)


def _require_customer_interconnect_type(interconnect_type: str) -> None:
    """A ``PARTNER`` interconnect is the partner's own circuit, not something a customer orders.

    Customers reach Partner Interconnect through a ``PARTNER`` *attachment*; Compute Engine
    refuses the interconnect itself, on Google Cloud as on S3NS.
    """
    if interconnect_type.upper() == "PARTNER":
        raise InvalidArgument(
            "Interconnect type 'PARTNER' is reserved for service providers. To use Partner "
            "Interconnect, create an interconnectAttachment of type 'PARTNER' instead."
        )
