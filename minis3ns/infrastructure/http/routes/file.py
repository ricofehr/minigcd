"""Filestore v1 routes."""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.requests import Request
from starlette.responses import Response

from ..envelope import json_response
from ..router import Router, read_json

if TYPE_CHECKING:
    from ....context import Context

PARENT = "/v1/projects/{project}/locations/{location}"


def build(context: "Context") -> list[Router]:
    router = Router("file")
    service = context.file

    @router.post(PARENT + "/instances")
    async def create_instance(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        context.ensure_project(params["project"])
        instance_id = request.query_params.get("instanceId", "")
        return json_response(service.create_instance(_parent(params), instance_id, body))

    @router.get(PARENT + "/instances")
    async def list_instances(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_instances(_parent(params)))

    @router.get(PARENT + "/operations/{operation}")
    async def get_operation(request: Request, params: dict[str, str]) -> Response:
        del request
        name = f"{_parent(params)}/operations/{params['operation']}"
        return json_response(service.get_operation(name))

    @router.get(PARENT + "/instances/{instance}")
    async def get_instance(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_instance(_instance(params)))

    @router.patch(PARENT + "/instances/{instance}")
    async def patch_instance(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        update_mask = request.query_params.get("updateMask", "")
        return json_response(service.patch_instance(_instance(params), body, update_mask))

    @router.delete(PARENT + "/instances/{instance}")
    async def delete_instance(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.delete_instance(_instance(params)))

    return [router]


def _parent(params: dict[str, str]) -> str:
    return f"projects/{params['project']}/locations/{params['location']}"


def _instance(params: dict[str, str]) -> str:
    return f"{_parent(params)}/instances/{params['instance']}"
