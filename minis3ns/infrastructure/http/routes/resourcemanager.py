"""Resource Manager v3 routes (plus the v1 project read the older tooling still uses)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.requests import Request
from starlette.responses import Response

from ..envelope import json_response
from ..router import Router, read_json

if TYPE_CHECKING:
    from ....context import Context

_CREATE_PREFIX = "create-"
"""Operation names embed the project id, which is how a poll finds its project again."""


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

    # --- v1 -----------------------------------------------------------------------------
    # Terraform's `google_project` is a handwritten resource that still calls v1, so the whole
    # project lifecycle has to exist here and not only the read.

    @router.post("/v1/projects")
    async def create_project_v1(request: Request, params: dict[str, str]) -> Response:
        del params
        project = service.create_project(_from_v1(await read_json(request)))
        context.serviceusage.bootstrap_project(project["projectId"])
        return json_response(_v1_operation(_as_v1(project)))

    @router.get("/v1/operations/{operation=**}")
    async def get_operation_v1(request: Request, params: dict[str, str]) -> Response:
        """v1 mutations return an Operation the provider polls until ``done``.

        The emulator's work is finished before the response is written, so this always answers
        done — but the route has to exist, or the provider polls a 404 until it times out.
        """
        del request
        name = params["operation"].rsplit("/", 1)[-1]
        return json_response(
            _v1_operation(_as_v1(service.get_project(name.removeprefix(_CREATE_PREFIX))))
        )

    # The policy is stored per project, not per API version, so a v1 binding is visible to v3.
    # `google_project_iam_member` and friends are handwritten resources that only speak v1.

    @router.post("/v1/projects/{project}:getIamPolicy")
    async def get_iam_policy_v1(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_iam_policy(f"projects/{params['project']}"))

    @router.post("/v1/projects/{project}:setIamPolicy")
    async def set_iam_policy_v1(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.set_iam_policy(f"projects/{params['project']}", body))

    @router.post("/v1/projects/{project}:testIamPermissions")
    async def test_iam_permissions_v1(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.test_iam_permissions(
                f"projects/{params['project']}", body.get("permissions", [])
            )
        )

    @router.get("/v1/projects/{project}")
    async def get_project_v1(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(_as_v1(service.get_project(params["project"])))

    @router.put("/v1/projects/{project}")
    async def update_project_v1(request: Request, params: dict[str, str]) -> Response:
        body = _from_v1(await read_json(request))
        return json_response(_as_v1(service.update_project(params["project"], body)))

    @router.delete("/v1/projects/{project}")
    async def delete_project_v1(request: Request, params: dict[str, str]) -> Response:
        del request
        service.delete_project(params["project"])
        return json_response({})

    return [router]


def _from_v1(body: dict) -> dict:
    """Translate a v1 request body into the v3 shape the service speaks.

    Both fields differ, and both travel: ``google_project`` sends the display name as ``name``
    and the hierarchy position as ``{"type": "folder", "id": "123"}``. Storing either verbatim
    left the v3 record holding a v1-shaped value that nothing downstream could read.
    """
    translated = dict(body)
    if isinstance(body.get("name"), str):
        translated.setdefault("displayName", body["name"])
    parent = body.get("parent")
    if isinstance(parent, dict):
        collection, identifier = parent.get("type"), parent.get("id")
        translated["parent"] = (
            f"{collection}s/{identifier}"
            if isinstance(collection, str) and identifier is not None
            else ""
        )
    return translated


def _as_v1(project: dict) -> dict:
    """Project resource in the v1 shape: ``lifecycleState`` and ``name`` instead of v3's."""
    return {
        "projectNumber": project["projectNumber"],
        "projectId": project["projectId"],
        "lifecycleState": project["state"],
        "name": project["displayName"],
        "createTime": project["createTime"],
        "labels": project.get("labels", {}),
        "parent": _v1_parent(project.get("parent", "")),
    }


def _v1_parent(parent: object) -> dict:
    """v3 says ``folders/123``; v1 says ``{"type": "folder", "id": "123"}``.

    Tolerant of a non-string, because a v3 caller can store anything under ``parent`` and a
    ``TypeError`` here would 500 every later read of that project.
    """
    if not isinstance(parent, str) or "/" not in parent:
        return {}
    collection, _, identifier = parent.partition("/")
    return {"type": collection.removesuffix("s"), "id": identifier}


def _v1_operation(project: dict) -> dict:
    """A finished v1 Operation carrying a Project.

    The ``@type`` matters: the provider decodes ``response`` by it, and the generic
    ``google.protobuf.Struct`` used elsewhere left it unable to find the project — so it fell
    back to polling and hung until the apply timed out.
    """
    return {
        "name": f"operations/{_CREATE_PREFIX}{project['projectId']}",
        "done": True,
        "response": {
            "@type": "type.googleapis.com/google.cloudresourcemanager.v1.Project",
            **project,
        },
    }


def _done_operation(resource: dict) -> dict:
    """Resource Manager mutations return an LRO; the emulator's work is already finished."""
    return {
        "name": f"operations/{resource.get('name', 'resource')}",
        "done": True,
        "response": {"@type": "type.googleapis.com/google.protobuf.Struct", **resource},
    }
