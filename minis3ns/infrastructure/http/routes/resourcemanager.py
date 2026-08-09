"""Resource Manager v3 routes (plus the v1 project read the older tooling still uses)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.requests import Request
from starlette.responses import Response

from ..envelope import json_response
from ..router import Router, read_json

if TYPE_CHECKING:
    from ....context import Context


def build(context: "Context") -> list[Router]:
    router = Router("cloudresourcemanager")
    service = context.resourcemanager

    @router.post("/v3/projects/{project}:getIamPolicy")
    async def get_iam_policy(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_iam_policy(f"projects/{params['project']}"))

    @router.post("/v3/projects/{project}:setIamPolicy")
    async def set_iam_policy(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.set_iam_policy(f"projects/{params['project']}", body))

    @router.post("/v3/projects/{project}:testIamPermissions")
    async def test_iam_permissions(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.test_iam_permissions(
                f"projects/{params['project']}", body.get("permissions", [])
            )
        )

    @router.post("/v3/projects")
    async def create_project(request: Request, params: dict[str, str]) -> Response:
        del params
        project = service.create_project(await read_json(request))
        context.serviceusage.bootstrap_project(project["projectId"])
        return json_response(_done_operation(project))

    @router.get("/v3/projects")
    async def list_projects(request: Request, params: dict[str, str]) -> Response:
        del params
        parent = request.query_params.get("parent", "")
        return json_response({"projects": service.list_projects(parent)})

    @router.get("/v3/projects/{project}")
    async def get_project(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_project(params["project"]))

    @router.patch("/v3/projects/{project}")
    async def update_project(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(_done_operation(service.update_project(params["project"], body)))

    @router.delete("/v3/projects/{project}")
    async def delete_project(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(_done_operation(service.delete_project(params["project"])))

    @router.post("/v3/folders")
    async def create_folder(request: Request, params: dict[str, str]) -> Response:
        del params
        return json_response(_done_operation(service.create_folder(await read_json(request))))

    @router.get("/v3/folders")
    async def list_folders(request: Request, params: dict[str, str]) -> Response:
        del params
        return json_response(
            {"folders": service.list_folders(request.query_params.get("parent", ""))}
        )

    @router.get("/v3/folders/{folder}")
    async def get_folder(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_folder(params["folder"]))

    @router.delete("/v3/folders/{folder}")
    async def delete_folder(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(_done_operation(service.delete_folder(params["folder"])))

    @router.get("/v1/projects/{project}")
    async def get_project_v1(request: Request, params: dict[str, str]) -> Response:
        del request
        project = service.get_project(params["project"])
        return json_response(
            {
                "projectNumber": project["projectNumber"],
                "projectId": project["projectId"],
                "lifecycleState": project["state"],
                "name": project["displayName"],
                "createTime": project["createTime"],
            }
        )

    return [router]


def _done_operation(resource: dict) -> dict:
    """Resource Manager mutations return an LRO; the emulator's work is already finished."""
    return {
        "name": f"operations/{resource.get('name', 'resource')}",
        "done": True,
        "response": {"@type": "type.googleapis.com/google.protobuf.Struct", **resource},
    }
