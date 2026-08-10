"""Cloud Router, Cloud NAT, Cloud VPN and Cloud Interconnect routes.

Registered onto the compute router, like the load-balancing ones. Cloud NAT has no routes of
its own: it lives in ``router.nats[]``, so configuring NAT is a ``routers.patch``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.requests import Request
from starlette.responses import Response

from ..envelope import json_response
from ..router import Router, read_json

if TYPE_CHECKING:
    from ....context import Context

BASE = "/compute/v1/projects/{project}"
REGIONAL = f"{BASE}/regions/{{region}}"
GLOBAL = f"{BASE}/global"


def register(router: Router, context: "Context") -> None:
    service = context.compute

    # --- Cloud Router and Cloud NAT -----------------------------------------------------
    @router.get(f"{REGIONAL}/routers/{{router_name}}/getRouterStatus")
    async def get_router_status(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.get_router_status(params["project"], params["region"], params["router_name"])
        )

    @router.post(f"{REGIONAL}/routers")
    async def insert_router(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.insert_router(params["project"], params["region"], body))

    @router.get(f"{REGIONAL}/routers")
    async def list_routers(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            _list("compute#routerList", service.list_routers(params["project"], params["region"]))
        )

    @router.get(f"{REGIONAL}/routers/{{router_name}}")
    async def get_router(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.get_router(params["project"], params["region"], params["router_name"])
        )

    @router.patch(f"{REGIONAL}/routers/{{router_name}}")
    async def patch_router(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.patch_router(params["project"], params["region"], params["router_name"], body)
        )

    @router.delete(f"{REGIONAL}/routers/{{router_name}}")
    async def delete_router(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.delete_router(params["project"], params["region"], params["router_name"])
        )

    # --- Cloud VPN ----------------------------------------------------------------------
    @router.post(f"{REGIONAL}/vpnGateways")
    async def insert_vpn_gateway(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.insert_vpn_gateway(params["project"], params["region"], body))

    @router.get(f"{REGIONAL}/vpnGateways")
    async def list_vpn_gateways(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            _list(
                "compute#vpnGatewayList",
                service.list_vpn_gateways(params["project"], params["region"]),
            )
        )

    @router.get(f"{REGIONAL}/vpnGateways/{{name}}")
    async def get_vpn_gateway(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.get_vpn_gateway(params["project"], params["region"], params["name"])
        )

    @router.delete(f"{REGIONAL}/vpnGateways/{{name}}")
    async def delete_vpn_gateway(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.delete_vpn_gateway(params["project"], params["region"], params["name"])
        )

    @router.post(f"{REGIONAL}/vpnTunnels")
    async def insert_vpn_tunnel(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.insert_vpn_tunnel(params["project"], params["region"], body))

    @router.get(f"{REGIONAL}/vpnTunnels")
    async def list_vpn_tunnels(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            _list(
                "compute#vpnTunnelList",
                service.list_vpn_tunnels(params["project"], params["region"]),
            )
        )

    @router.get(f"{REGIONAL}/vpnTunnels/{{name}}")
    async def get_vpn_tunnel(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.get_vpn_tunnel(params["project"], params["region"], params["name"])
        )

    @router.delete(f"{REGIONAL}/vpnTunnels/{{name}}")
    async def delete_vpn_tunnel(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.delete_vpn_tunnel(params["project"], params["region"], params["name"])
        )

    @router.post(f"{GLOBAL}/externalVpnGateways")
    async def insert_external_gateway(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.insert_external_vpn_gateway(params["project"], body))

    @router.get(f"{GLOBAL}/externalVpnGateways")
    async def list_external_gateways(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            _list(
                "compute#externalVpnGatewayList",
                service.list_external_vpn_gateways(params["project"]),
            )
        )

    @router.get(f"{GLOBAL}/externalVpnGateways/{{name}}")
    async def get_external_gateway(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_external_vpn_gateway(params["project"], params["name"]))

    @router.delete(f"{GLOBAL}/externalVpnGateways/{{name}}")
    async def delete_external_gateway(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.delete_external_vpn_gateway(params["project"], params["name"]))

    # --- Cloud Interconnect -------------------------------------------------------------
    @router.post(f"{GLOBAL}/interconnects")
    async def insert_interconnect(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.insert_interconnect(params["project"], body))

    @router.get(f"{GLOBAL}/interconnects")
    async def list_interconnects(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            _list("compute#interconnectList", service.list_interconnects(params["project"]))
        )

    @router.get(f"{GLOBAL}/interconnects/{{name}}")
    async def get_interconnect(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_interconnect(params["project"], params["name"]))

    @router.delete(f"{GLOBAL}/interconnects/{{name}}")
    async def delete_interconnect(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.delete_interconnect(params["project"], params["name"]))

    @router.post(f"{REGIONAL}/interconnectAttachments")
    async def insert_attachment(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.insert_interconnect_attachment(params["project"], params["region"], body)
        )

    @router.get(f"{REGIONAL}/interconnectAttachments")
    async def list_attachments(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            _list(
                "compute#interconnectAttachmentList",
                service.list_interconnect_attachments(params["project"], params["region"]),
            )
        )

    @router.get(f"{REGIONAL}/interconnectAttachments/{{name}}")
    async def get_attachment(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.get_interconnect_attachment(params["project"], params["region"], params["name"])
        )

    @router.delete(f"{REGIONAL}/interconnectAttachments/{{name}}")
    async def delete_attachment(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.delete_interconnect_attachment(
                params["project"], params["region"], params["name"]
            )
        )


def _list(kind: str, items: list) -> dict:
    return {"kind": kind, "id": "projects/minis3ns", "items": items}
