"""Secret Manager v1 routes, for global and regional secrets alike."""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.requests import Request
from starlette.responses import Response

from ....domain.errors import NotFound
from ..envelope import json_response
from ..router import Router, read_json
from .iam_methods import add_iam_routes

if TYPE_CHECKING:
    from ....context import Context

_PARENTS = ("/v1/projects/{project}", "/v1/projects/{project}/locations/{location}")


def build(context: "Context") -> list[Router]:
    router = Router("secretmanager")
    service = context.secretmanager

    # --- custom methods, before the catch-all routes -------------------------------------
    add_iam_routes(router, "v1", service)

    @router.post("/v1/{name=**}:addVersion")
    async def add_version(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.add_version(params["name"], body))

    @router.get("/v1/{name=**}:access")
    async def access_version(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.access_version(params["name"]))

    for verb, state in (("enable", "ENABLED"), ("disable", "DISABLED"), ("destroy", "DESTROYED")):
        router.add("POST", f"/v1/{{name=**}}:{verb}", _state_handler(service, state))

    # --- collections --------------------------------------------------------------------
    async def create_secret(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        context.ensure_project(params["project"])
        return json_response(
            service.create_secret(_parent(params), request.query_params.get("secretId", ""), body)
        )

    async def list_secrets(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_secrets(_parent(params)))

    for parent in _PARENTS:
        router.add("POST", f"{parent}/secrets", create_secret)
        router.add("GET", f"{parent}/secrets", list_secrets)

    @router.get("/v1/{parent=**}/versions")
    async def list_versions(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_versions(params["parent"]))

    # --- catch-all get, patch and delete -------------------------------------------------
    @router.get("/v1/{name=**}")
    async def get_resource(request: Request, params: dict[str, str]) -> Response:
        del request
        name = params["name"]
        if _kind(name) == "versions":
            return json_response(service.get_version(name))
        return json_response(service.get_secret(_secret(name)))

    @router.patch("/v1/{name=**}")
    async def patch_secret(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        update_mask = request.query_params.get("updateMask", "")
        return json_response(service.patch_secret(_secret(params["name"]), body, update_mask))

    @router.delete("/v1/{name=**}")
    async def delete_secret(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.delete_secret(_secret(params["name"])))

    return [router]


def _state_handler(service, state: str):
    async def handler(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.set_version_state(params["name"], state))

    return handler


def _parent(params: dict[str, str]) -> str:
    parent = f"projects/{params['project']}"
    return f"{parent}/locations/{params['location']}" if "location" in params else parent


def _kind(name: str) -> str:
    parts = name.strip("/").split("/")
    return parts[-2] if len(parts) >= 2 else ""


def _secret(name: str) -> str:
    if _kind(name) != "secrets":
        raise NotFound(f"{name!r} is not a Secret Manager secret.")
    return name
