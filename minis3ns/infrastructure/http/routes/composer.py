"""Managed Service for Apache Airflow (Composer) v1 routes."""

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
    router = Router("composer")
    service = context.composer

    @router.post(PARENT + "/environments")
    async def create_environment(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        context.ensure_project(params["project"])
        return json_response(service.create_environment(_parent(params), body))

    @router.get(PARENT + "/environments")
    async def list_environments(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_environments(_parent(params)))

    @router.get(PARENT + "/operations/{operation}")
    async def get_operation(request: Request, params: dict[str, str]) -> Response:
        del request
        name = f"{_parent(params)}/operations/{params['operation']}"
        return json_response(service.get_operation(name))

    @router.get(PARENT + "/environments/{environment}")
    async def get_environment(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_environment(_environment(params)))

    @router.patch(PARENT + "/environments/{environment}")
    async def patch_environment(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        update_mask = request.query_params.get("updateMask", "")
        return json_response(service.patch_environment(_environment(params), body, update_mask))

    @router.delete(PARENT + "/environments/{environment}")
    async def delete_environment(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.delete_environment(_environment(params)))

    return [router]


def _parent(params: dict[str, str]) -> str:
    return f"projects/{params['project']}/locations/{params['location']}"


def _environment(params: dict[str, str]) -> str:
    return f"{_parent(params)}/environments/{params['environment']}"
