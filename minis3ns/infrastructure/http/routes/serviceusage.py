"""Service Usage v1 routes."""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.requests import Request
from starlette.responses import Response

from ..envelope import json_response
from ..router import Router, read_json

if TYPE_CHECKING:
    from ....context import Context


def build(context: "Context") -> list[Router]:
    router = Router("serviceusage")
    service = context.serviceusage

    @router.post("/v1/projects/{project}/services:batchEnable")
    async def batch_enable(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        context.ensure_project(params["project"])
        records = service.batch_enable(params["project"], body.get("serviceIds", []))
        return json_response(
            {"name": "operations/batchEnable", "done": True, "response": {"services": records}}
        )

    @router.post("/v1/projects/{project}/services/{service_name}:enable")
    async def enable(request: Request, params: dict[str, str]) -> Response:
        del request
        context.ensure_project(params["project"])
        record = service.enable(params["project"], params["service_name"])
        return json_response({"name": "operations/enable", "done": True, "response": record})

    @router.post("/v1/projects/{project}/services/{service_name}:disable")
    async def disable(request: Request, params: dict[str, str]) -> Response:
        del request
        record = service.disable(params["project"], params["service_name"])
        return json_response({"name": "operations/disable", "done": True, "response": record})

    @router.get("/v1/projects/{project}/services/{service_name}")
    async def get(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get(params["project"], params["service_name"]))

    @router.get("/v1/projects/{project}/services")
    async def list_services(request: Request, params: dict[str, str]) -> Response:
        state_filter = request.query_params.get("filter", "")
        return json_response({"services": service.list(params["project"], state_filter)})

    return [router]
