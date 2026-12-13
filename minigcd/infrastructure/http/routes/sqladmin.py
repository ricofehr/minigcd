"""Cloud SQL Admin v1beta4 routes.

Unlike the ``projects/*/locations/*`` APIs, Cloud SQL keeps its own path root (``/sql``) and
names children positionally, so plain segment templates are enough.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.requests import Request
from starlette.responses import Response

from ..envelope import json_response
from ..router import Router, read_json

if TYPE_CHECKING:
    from ....context import Context

ROOT = "/sql/v1beta4"


def build(context: "Context") -> list[Router]:
    router = Router("sqladmin")
    service = context.sqladmin

    # --- flags and tiers (no instance in the path) ---------------------------------------
    @router.get(f"{ROOT}/flags")
    async def list_flags(request: Request, params: dict[str, str]) -> Response:
        del request, params
        return json_response(service.list_flags())

    @router.get(f"{ROOT}/projects/{{project}}/tiers")
    async def list_tiers(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_tiers(params["project"]))

    # --- databases ----------------------------------------------------------------------
    @router.post(f"{ROOT}/projects/{{project}}/instances/{{instance}}/databases")
    async def insert_database(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.insert_database(params["project"], params["instance"], body))

    @router.get(f"{ROOT}/projects/{{project}}/instances/{{instance}}/databases/{{database}}")
    async def get_database(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.get_database(params["project"], params["instance"], params["database"])
        )

    @router.get(f"{ROOT}/projects/{{project}}/instances/{{instance}}/databases")
    async def list_databases(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_databases(params["project"], params["instance"]))

    @router.patch(f"{ROOT}/projects/{{project}}/instances/{{instance}}/databases/{{database}}")
    async def patch_database(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.patch_database(params["project"], params["instance"], params["database"], body)
        )

    @router.put(f"{ROOT}/projects/{{project}}/instances/{{instance}}/databases/{{database}}")
    async def update_database(request: Request, params: dict[str, str]) -> Response:
        return await patch_database(request, params)

    @router.delete(f"{ROOT}/projects/{{project}}/instances/{{instance}}/databases/{{database}}")
    async def delete_database(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.delete_database(params["project"], params["instance"], params["database"])
        )

    # --- users --------------------------------------------------------------------------
    @router.post(f"{ROOT}/projects/{{project}}/instances/{{instance}}/users")
    async def insert_user(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.insert_user(params["project"], params["instance"], body))

    @router.get(f"{ROOT}/projects/{{project}}/instances/{{instance}}/users")
    async def list_users(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_users(params["project"], params["instance"]))

    @router.put(f"{ROOT}/projects/{{project}}/instances/{{instance}}/users")
    async def update_user(request: Request, params: dict[str, str]) -> Response:
        """The name is a query parameter here, not a path segment — a Cloud SQL quirk."""
        body = await read_json(request)
        name = request.query_params.get("name", body.get("name", ""))
        return json_response(service.update_user(params["project"], params["instance"], name, body))

    @router.delete(f"{ROOT}/projects/{{project}}/instances/{{instance}}/users")
    async def delete_user(request: Request, params: dict[str, str]) -> Response:
        return json_response(
            service.delete_user(
                params["project"], params["instance"], request.query_params.get("name", "")
            )
        )

    # --- backup runs --------------------------------------------------------------------
    @router.post(f"{ROOT}/projects/{{project}}/instances/{{instance}}/backupRuns")
    async def insert_backup_run(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.insert_backup_run(params["project"], params["instance"], body))

    @router.get(f"{ROOT}/projects/{{project}}/instances/{{instance}}/backupRuns/{{run}}")
    async def get_backup_run(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.get_backup_run(params["project"], params["instance"], params["run"])
        )

    @router.get(f"{ROOT}/projects/{{project}}/instances/{{instance}}/backupRuns")
    async def list_backup_runs(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_backup_runs(params["project"], params["instance"]))

    @router.delete(f"{ROOT}/projects/{{project}}/instances/{{instance}}/backupRuns/{{run}}")
    async def delete_backup_run(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.delete_backup_run(params["project"], params["instance"], params["run"])
        )

    # --- instance lifecycle methods ------------------------------------------------------
    @router.post(f"{ROOT}/projects/{{project}}/instances/{{instance}}/restart")
    async def restart(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.set_instance_state(params["project"], params["instance"], "RUNNABLE")
        )

    # --- operations ---------------------------------------------------------------------
    @router.get(f"{ROOT}/projects/{{project}}/operations/{{operation}}")
    async def get_operation(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_operation(params["project"], params["operation"]))

    @router.get(f"{ROOT}/projects/{{project}}/operations")
    async def list_operations(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_operations(params["project"]))

    # --- instances ----------------------------------------------------------------------
    @router.post(f"{ROOT}/projects/{{project}}/instances")
    async def insert_instance(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        context.ensure_project(params["project"])
        return json_response(service.insert_instance(params["project"], body))

    @router.get(f"{ROOT}/projects/{{project}}/instances/{{instance}}")
    async def get_instance(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_instance(params["project"], params["instance"]))

    @router.get(f"{ROOT}/projects/{{project}}/instances")
    async def list_instances(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_instances(params["project"]))

    @router.patch(f"{ROOT}/projects/{{project}}/instances/{{instance}}")
    async def patch_instance(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.patch_instance(params["project"], params["instance"], body))

    @router.put(f"{ROOT}/projects/{{project}}/instances/{{instance}}")
    async def update_instance(request: Request, params: dict[str, str]) -> Response:
        return await patch_instance(request, params)

    @router.delete(f"{ROOT}/projects/{{project}}/instances/{{instance}}")
    async def delete_instance(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.delete_instance(params["project"], params["instance"]))

    return [router]
