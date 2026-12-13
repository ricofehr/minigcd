"""Cloud Run v2 routes: services, jobs, executions and their operations."""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.requests import Request
from starlette.responses import Response

from ..envelope import json_response
from ..router import Router, read_json
from .iam_methods import add_iam_routes

if TYPE_CHECKING:
    from ....context import Context

PARENT = "/v2/projects/{project}/locations/{location}"
SERVICE = PARENT + "/services/{service}"
JOB = PARENT + "/jobs/{job}"


def build(context: "Context") -> list[Router]:
    router = Router("run")
    run = context.run

    add_iam_routes(router, "v2", run)

    @router.get(PARENT + "/operations/{operation}")
    async def get_operation(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            run.get_operation(f"{_parent(params)}/operations/{params['operation']}")
        )

    # --- services -----------------------------------------------------------------------
    @router.post(PARENT + "/services")
    async def create_service(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        context.ensure_project(params["project"])
        project_number = context.resourcemanager.get_project(params["project"])["projectNumber"]
        service_id = request.query_params.get("serviceId", "")
        return json_response(run.create_service(_parent(params), service_id, project_number, body))

    @router.get(PARENT + "/services")
    async def list_services(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(run.list_services(_parent(params)))

    @router.get(SERVICE)
    async def get_service(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(run.get_service(_service(params)))

    @router.patch(SERVICE)
    async def update_service(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(run.update_service(_service(params), body))

    @router.delete(SERVICE)
    async def delete_service(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(run.delete_service(_service(params)))

    # --- jobs and executions ------------------------------------------------------------
    @router.post(JOB + ":run")
    async def run_job(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(run.run_job(_job(params)))

    @router.post(PARENT + "/jobs")
    async def create_job(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        context.ensure_project(params["project"])
        job_id = request.query_params.get("jobId", "")
        return json_response(run.create_job(_parent(params), job_id, body))

    @router.get(PARENT + "/jobs")
    async def list_jobs(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(run.list_jobs(_parent(params)))

    @router.get(JOB + "/executions")
    async def list_executions(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(run.list_executions(_job(params)))

    @router.get(JOB + "/executions/{execution}")
    async def get_execution(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(run.get_execution(f"{_job(params)}/executions/{params['execution']}"))

    @router.get(JOB)
    async def get_job(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(run.get_job(_job(params)))

    @router.patch(JOB)
    async def update_job(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(run.update_job(_job(params), body))

    @router.delete(JOB)
    async def delete_job(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(run.delete_job(_job(params)))

    return [router]


def _parent(params: dict[str, str]) -> str:
    return f"projects/{params['project']}/locations/{params['location']}"


def _service(params: dict[str, str]) -> str:
    return f"{_parent(params)}/services/{params['service']}"


def _job(params: dict[str, str]) -> str:
    return f"{_parent(params)}/jobs/{params['job']}"
