"""Storage Transfer Service v1 routes: transfer jobs and agent pools."""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.requests import Request
from starlette.responses import Response

from ....domain import catalog
from ..envelope import json_response
from ..router import Router, read_json

if TYPE_CHECKING:
    from ....context import Context

POOLS = "/v1/projects/{project}/agentPools"


def build(context: "Context") -> list[Router]:
    router = Router("storagetransfer")
    service = context.storagetransfer

    # --- transfer jobs ------------------------------------------------------------------
    def require_project(body: dict) -> None:
        """Transfer jobs carry their project in the body, out of the gateway's sight."""
        project_id = body.get("projectId")
        if isinstance(project_id, str) and project_id:
            context.ensure_project(project_id)
            context.require_service_enabled(project_id, catalog.get("storagetransfer"))

    @router.post("/v1/transferJobs")
    async def create_job(request: Request, params: dict[str, str]) -> Response:
        del params
        body = await read_json(request)
        require_project(body)
        return json_response(service.create_job(body))

    @router.get("/v1/transferJobs")
    async def list_jobs(request: Request, params: dict[str, str]) -> Response:
        del params
        return json_response(service.list_jobs(request.query_params.get("filter", "")))

    @router.get("/v1/transferJobs/{job}")
    async def get_job(request: Request, params: dict[str, str]) -> Response:
        project_id = request.query_params.get("projectId", "")
        return json_response(service.get_job(f"transferJobs/{params['job']}", project_id))

    @router.patch("/v1/transferJobs/{job}")
    async def patch_job(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        require_project(body)
        return json_response(service.patch_job(f"transferJobs/{params['job']}", body))

    @router.delete("/v1/transferJobs/{job}")
    async def delete_job(request: Request, params: dict[str, str]) -> Response:
        project_id = request.query_params.get("projectId", "")
        return json_response(service.delete_job(f"transferJobs/{params['job']}", project_id))

    # --- agent pools --------------------------------------------------------------------
    @router.post(POOLS)
    async def create_pool(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        context.ensure_project(params["project"])
        pool_id = request.query_params.get("agentPoolId", "")
        return json_response(service.create_pool(params["project"], pool_id, body))

    @router.get(POOLS)
    async def list_pools(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_pools(params["project"]))

    @router.get(POOLS + "/{pool}")
    async def get_pool(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_pool(_pool(params)))

    @router.patch(POOLS + "/{pool}")
    async def patch_pool(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        update_mask = request.query_params.get("updateMask", "")
        return json_response(service.patch_pool(_pool(params), body, update_mask))

    @router.delete(POOLS + "/{pool}")
    async def delete_pool(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.delete_pool(_pool(params)))

    return [router]


def _pool(params: dict[str, str]) -> str:
    return f"projects/{params['project']}/agentPools/{params['pool']}"
