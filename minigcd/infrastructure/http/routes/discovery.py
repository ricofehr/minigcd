"""API Discovery Service routes."""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.requests import Request
from starlette.responses import Response

from ..envelope import json_response
from ..router import Router

if TYPE_CHECKING:
    from ....context import Context


def build(context: "Context") -> list[Router]:
    router = Router("discovery")
    service = context.discovery

    @router.get("/discovery/v1/apis/{api}/{version}/rest")
    async def get_rest(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_rest(params["api"], params["version"]))

    @router.get("/discovery/v1/apis")
    async def list_apis(request: Request, params: dict[str, str]) -> Response:
        del params
        return json_response(
            service.list_apis(
                request.query_params.get("name", ""),
                request.query_params.get("preferred", "").lower() == "true",
            )
        )

    return [router]
