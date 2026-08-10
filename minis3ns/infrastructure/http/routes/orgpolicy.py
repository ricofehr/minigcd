"""Organization Policy Service v2 routes.

Every method hangs off a ``projects/*``, ``folders/*`` or ``organizations/*`` parent, so the
templates use ``{parent=**}`` and let the trailing collection literal do the routing.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.requests import Request
from starlette.responses import Response

from ..envelope import json_response
from ..router import Router, read_json

if TYPE_CHECKING:
    from ....context import Context


def build(context: "Context") -> list[Router]:
    router = Router("orgpolicy")
    service = context.orgpolicy

    @router.get("/v2/{name=**}:getEffectivePolicy")
    async def get_effective_policy(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_effective_policy(params["name"]))

    # --- constraints --------------------------------------------------------------------
    @router.get("/v2/{parent=**}/constraints")
    async def list_constraints(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_constraints(params["parent"]))

    @router.post("/v2/{parent=**}/customConstraints")
    async def create_custom_constraint(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.create_custom_constraint(params["parent"], body))

    @router.get("/v2/{parent=**}/customConstraints")
    async def list_custom_constraints(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_custom_constraints(params["parent"]))

    # --- policies -----------------------------------------------------------------------
    @router.post("/v2/{parent=**}/policies")
    async def create_policy(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.create_policy(params["parent"], body))

    @router.get("/v2/{parent=**}/policies")
    async def list_policies(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_policies(params["parent"]))

    # --- catch-all get, patch and delete -------------------------------------------------
    @router.get("/v2/{name=**}")
    async def get_resource(request: Request, params: dict[str, str]) -> Response:
        del request
        name = params["name"]
        if "/customConstraints/" in name:
            return json_response(service.get_custom_constraint(name))
        return json_response(service.get_policy(name))

    @router.patch("/v2/{name=**}")
    async def patch_policy(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.patch_policy(params["name"], body))

    @router.delete("/v2/{name=**}")
    async def delete_resource(request: Request, params: dict[str, str]) -> Response:
        del request
        name = params["name"]
        if "/customConstraints/" in name:
            return json_response(service.delete_custom_constraint(name))
        return json_response(service.delete_policy(name))

    return [router]
