"""Essential Contacts v1 routes, on projects, folders and organizations."""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.requests import Request
from starlette.responses import Response

from ..envelope import json_response
from ..router import Router, read_json

if TYPE_CHECKING:
    from ....context import Context


def build(context: "Context") -> list[Router]:
    router = Router("essentialcontacts")
    service = context.essentialcontacts

    @router.post("/v1/projects/{project}/contacts")
    async def create_project_contact(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        context.ensure_project(params["project"])
        return json_response(service.create_contact(f"projects/{params['project']}", body))

    @router.post("/v1/{parent=**}/contacts")
    async def create_contact(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.create_contact(params["parent"], body))

    @router.get("/v1/{parent=**}/contacts")
    async def list_contacts(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_contacts(params["parent"]))

    @router.get("/v1/{name=**}")
    async def get_contact(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_contact(params["name"]))

    @router.patch("/v1/{name=**}")
    async def patch_contact(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        update_mask = request.query_params.get("updateMask", "")
        return json_response(service.patch_contact(params["name"], body, update_mask))

    @router.delete("/v1/{name=**}")
    async def delete_contact(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.delete_contact(params["name"]))

    return [router]
