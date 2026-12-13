"""API Keys v2 routes."""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.requests import Request
from starlette.responses import Response

from ..envelope import json_response
from ..router import Router, read_json

if TYPE_CHECKING:
    from ....context import Context


def build(context: "Context") -> list[Router]:
    router = Router("apikeys")
    service = context.apikeys

    @router.post("/v2/projects/{project}/locations/{location}/keys")
    async def create(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        body.setdefault("keyId", request.query_params.get("keyId", ""))
        key = service.create(params["project"], params["location"], body)
        return json_response({"name": f"operations/{key['uid']}", "done": True, "response": key})

    @router.get("/v2/projects/{project}/locations/{location}/keys/{key}/keyString")
    async def get_key_string(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_key_string(_name(params)))

    @router.get("/v2/projects/{project}/locations/{location}/keys/{key}")
    async def get(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get(_name(params)))

    @router.get("/v2/projects/{project}/locations/{location}/keys")
    async def list_keys(request: Request, params: dict[str, str]) -> Response:
        del request
        parent = f"projects/{params['project']}/locations/{params['location']}"
        return json_response({"keys": service.list(parent)})

    @router.patch("/v2/projects/{project}/locations/{location}/keys/{key}")
    async def update(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        key = service.update(_name(params), body)
        return json_response({"name": f"operations/{key['uid']}", "done": True, "response": key})

    @router.delete("/v2/projects/{project}/locations/{location}/keys/{key}")
    async def delete(request: Request, params: dict[str, str]) -> Response:
        del request
        key = service.delete(_name(params))
        return json_response({"name": f"operations/{key['uid']}", "done": True, "response": key})

    return [router]


def _name(params: dict[str, str]) -> str:
    return f"projects/{params['project']}/locations/{params['location']}/keys/{params['key']}"
