"""GKE (container v1) routes. Autopilot only, so there are no node-pool routes."""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.requests import Request
from starlette.responses import Response

from ..envelope import json_response
from ..router import Router, read_json

if TYPE_CHECKING:
    from ....context import Context

BASE = "/v1/projects/{project}/locations/{location}"


def build(context: "Context") -> list[Router]:
    router = Router("container")
    service = context.container

    @router.post(f"{BASE}/clusters/{{cluster}}:setResourceLabels")
    async def set_resource_labels(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.set_resource_labels(
                params["project"], params["location"], params["cluster"], body
            )
        )

    @router.post(f"{BASE}/clusters")
    async def create_cluster(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        context.ensure_project(params["project"])
        return json_response(service.create_cluster(params["project"], params["location"], body))

    @router.get(f"{BASE}/clusters")
    async def list_clusters(request: Request, params: dict[str, str]) -> Response:
        del request
        clusters = service.list_clusters(params["project"], params["location"])
        return json_response({"clusters": clusters})

    @router.get(f"{BASE}/clusters/{{cluster}}")
    async def get_cluster(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.get_cluster(params["project"], params["location"], params["cluster"])
        )

    @router.put(f"{BASE}/clusters/{{cluster}}")
    async def update_cluster(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.update_cluster(params["project"], params["location"], params["cluster"], body)
        )

    @router.delete(f"{BASE}/clusters/{{cluster}}")
    async def delete_cluster(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.delete_cluster(params["project"], params["location"], params["cluster"])
        )

    @router.get(f"{BASE}/operations")
    async def list_operations(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            {"operations": service.list_operations(params["project"], params["location"])}
        )

    @router.get(f"{BASE}/operations/{{operation}}")
    async def get_operation(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.get_operation(params["project"], params["location"], params["operation"])
        )

    @router.get(f"{BASE}/serverConfig")
    async def server_config(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.server_config(params["location"]))

    return [router]
