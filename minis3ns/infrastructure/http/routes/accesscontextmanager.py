"""Access Context Manager v1 routes.

Access policies are top-level (``accessPolicies/123``), not project-scoped, which is why this
API's native prefix is unambiguous where the other new services need segment patterns.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.requests import Request
from starlette.responses import Response

from ..envelope import json_response
from ..router import Router, read_json

if TYPE_CHECKING:
    from ....context import Context

POLICY = "/v1/accessPolicies/{policy}"


def build(context: "Context") -> list[Router]:
    router = Router("accesscontextmanager")
    service = context.accesscontextmanager

    # --- access levels ------------------------------------------------------------------
    @router.post(f"{POLICY}/accessLevels")
    async def create_access_level(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.create_access_level(_parent(params), body))

    @router.get(f"{POLICY}/accessLevels")
    async def list_access_levels(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_access_levels(_parent(params)))

    @router.get(f"{POLICY}/accessLevels/{{level}}")
    async def get_access_level(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_access_level(_level(params)))

    @router.patch(f"{POLICY}/accessLevels/{{level}}")
    async def patch_access_level(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.patch_access_level(_level(params), body))

    @router.delete(f"{POLICY}/accessLevels/{{level}}")
    async def delete_access_level(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.delete_access_level(_level(params)))

    # --- service perimeters -------------------------------------------------------------
    @router.post(f"{POLICY}/servicePerimeters")
    async def create_perimeter(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.create_service_perimeter(_parent(params), body))

    @router.get(f"{POLICY}/servicePerimeters")
    async def list_perimeters(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_service_perimeters(_parent(params)))

    @router.get(f"{POLICY}/servicePerimeters/{{perimeter}}")
    async def get_perimeter(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_service_perimeter(_perimeter(params)))

    @router.patch(f"{POLICY}/servicePerimeters/{{perimeter}}")
    async def patch_perimeter(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.patch_service_perimeter(_perimeter(params), body))

    @router.delete(f"{POLICY}/servicePerimeters/{{perimeter}}")
    async def delete_perimeter(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.delete_service_perimeter(_perimeter(params)))

    # --- access policies ----------------------------------------------------------------
    @router.post("/v1/accessPolicies")
    async def create_access_policy(request: Request, params: dict[str, str]) -> Response:
        del params
        body = await read_json(request)
        return json_response(service.create_access_policy(body))

    @router.get("/v1/accessPolicies")
    async def list_access_policies(request: Request, params: dict[str, str]) -> Response:
        del params
        return json_response(service.list_access_policies(request.query_params.get("parent", "")))

    @router.get(POLICY)
    async def get_access_policy(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_access_policy(_parent(params)))

    @router.patch(POLICY)
    async def patch_access_policy(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.patch_access_policy(_parent(params), body))

    @router.delete(POLICY)
    async def delete_access_policy(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.delete_access_policy(_parent(params)))

    return [router]


def _parent(params: dict[str, str]) -> str:
    return f"accessPolicies/{params['policy']}"


def _level(params: dict[str, str]) -> str:
    return f"{_parent(params)}/accessLevels/{params['level']}"


def _perimeter(params: dict[str, str]) -> str:
    return f"{_parent(params)}/servicePerimeters/{params['perimeter']}"
