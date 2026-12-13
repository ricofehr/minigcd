"""Access Approval v1 routes."""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.requests import Request
from starlette.responses import Response

from ..envelope import json_response
from ..router import Router, read_json

if TYPE_CHECKING:
    from ....context import Context


def build(context: "Context") -> list[Router]:
    router = Router("accessapproval")
    service = context.accessapproval

    # --- approval request lifecycle -----------------------------------------------------
    @router.post("/v1/{name=**}:approve")
    async def approve(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.approve_request(params["name"], body))

    @router.post("/v1/{name=**}:dismiss")
    async def dismiss(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.dismiss_request(params["name"]))

    @router.post("/v1/{name=**}:invalidate")
    async def invalidate(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.invalidate_request(params["name"]))

    # --- approval requests --------------------------------------------------------------
    @router.post("/v1/{parent=**}/approvalRequests")
    async def create_request(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.create_request(params["parent"], body))

    @router.get("/v1/{parent=**}/approvalRequests")
    async def list_requests(request: Request, params: dict[str, str]) -> Response:
        return json_response(
            service.list_requests(params["parent"], request.query_params.get("filter", ""))
        )

    @router.get("/v1/{parent=**}/approvalRequests/{request_id}")
    async def get_request(request: Request, params: dict[str, str]) -> Response:
        del request
        name = f"{params['parent']}/approvalRequests/{params['request_id']}"
        return json_response(service.get_request(name))

    # --- settings -----------------------------------------------------------------------
    @router.get("/v1/{parent=**}/accessApprovalSettings")
    async def get_settings(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_settings(params["parent"]))

    @router.patch("/v1/{parent=**}/accessApprovalSettings")
    async def update_settings(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.update_settings(params["parent"], body))

    @router.delete("/v1/{parent=**}/accessApprovalSettings")
    async def delete_settings(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.delete_settings(params["parent"]))

    return [router]
