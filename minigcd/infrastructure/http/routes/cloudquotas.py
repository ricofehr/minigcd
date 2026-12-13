"""Cloud Quotas v1 routes: quota preferences under projects, folders and organizations."""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.requests import Request
from starlette.responses import Response

from ..envelope import json_response
from ..router import Router, read_json

if TYPE_CHECKING:
    from ....context import Context


def build(context: "Context") -> list[Router]:
    router = Router("cloudquotas")
    service = context.cloudquotas

    @router.post("/v1/projects/{project}/locations/{location}/quotaPreferences")
    async def create_project_preference(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        context.ensure_project(params["project"])
        parent = f"projects/{params['project']}/locations/{params['location']}"
        preference_id = request.query_params.get("quotaPreferenceId", "")
        return json_response(service.create_preference(parent, preference_id, body))

    @router.post("/v1/{parent=**}/quotaPreferences")
    async def create_preference(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        preference_id = request.query_params.get("quotaPreferenceId", "")
        return json_response(service.create_preference(params["parent"], preference_id, body))

    @router.get("/v1/{parent=**}/quotaPreferences")
    async def list_preferences(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_preferences(params["parent"]))

    @router.get("/v1/{name=**}")
    async def get_preference(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_preference(params["name"]))

    @router.patch("/v1/{name=**}")
    async def patch_preference(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        update_mask = request.query_params.get("updateMask", "")
        return json_response(service.patch_preference(params["name"], body, update_mask))

    return [router]
