"""IAM v1 and Service Account Credentials routes."""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.requests import Request
from starlette.responses import Response

from ..envelope import json_response
from ..router import Router, read_json
from . import federation

if TYPE_CHECKING:
    from ....context import Context


def build(context: "Context") -> list[Router]:
    return [_iam_router(context), _credentials_router(context)]


def _iam_router(context: "Context") -> Router:
    router = Router("iam")
    service = context.iam

    @router.post("/v1/projects/{project}/serviceAccounts")
    async def create_service_account(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        context.ensure_project(params["project"])
        return json_response(service.create_service_account(params["project"], body))

    @router.get("/v1/projects/{project}/serviceAccounts")
    async def list_service_accounts(request: Request, params: dict[str, str]) -> Response:
        del request
        accounts = service.list_service_accounts(params["project"])
        return json_response({"accounts": accounts})

    @router.post("/v1/projects/{project}/serviceAccounts/{email}:disable")
    async def disable_account(request: Request, params: dict[str, str]) -> Response:
        del request
        service.set_service_account_disabled(params["email"], True)
        return json_response({})

    @router.post("/v1/projects/{project}/serviceAccounts/{email}:enable")
    async def enable_account(request: Request, params: dict[str, str]) -> Response:
        del request
        service.set_service_account_disabled(params["email"], False)
        return json_response({})

    @router.post("/v1/projects/{project}/serviceAccounts/{email}/keys")
    async def create_key(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.create_key(params["email"]))

    @router.get("/v1/projects/{project}/serviceAccounts/{email}/keys")
    async def list_keys(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response({"keys": service.list_keys(params["email"])})

    @router.delete("/v1/projects/{project}/serviceAccounts/{email}/keys/{key}")
    async def delete_key(request: Request, params: dict[str, str]) -> Response:
        del request
        name = (
            f"projects/{params['project']}/serviceAccounts/{params['email']}/keys/{params['key']}"
        )
        service.delete_key(name)
        return json_response({})

    @router.get("/v1/projects/{project}/serviceAccounts/{email}")
    async def get_service_account(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_service_account(params["email"]))

    @router.patch("/v1/projects/{project}/serviceAccounts/{email}")
    async def patch_service_account(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.update_service_account(params["email"], body.get("serviceAccount", body))
        )

    @router.put("/v1/projects/{project}/serviceAccounts/{email}")
    async def put_service_account(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.update_service_account(params["email"], body))

    @router.delete("/v1/projects/{project}/serviceAccounts/{email}")
    async def delete_service_account(request: Request, params: dict[str, str]) -> Response:
        del request
        service.delete_service_account(params["email"])
        return json_response({})

    @router.post("/v1/projects/{project}/roles")
    async def create_role(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.create_role(f"projects/{params['project']}", body))

    @router.get("/v1/projects/{project}/roles")
    async def list_roles(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response({"roles": service.list_roles(f"projects/{params['project']}")})

    @router.get("/v1/projects/{project}/roles/{role}")
    async def get_role(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.get_role(f"projects/{params['project']}/roles/{params['role']}")
        )

    @router.delete("/v1/projects/{project}/roles/{role}")
    async def delete_role(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.delete_role(f"projects/{params['project']}/roles/{params['role']}")
        )

    # Workforce and workload identity federation are IAM resources too; they register onto
    # this router from their own module to keep both files readable.
    federation.register(router, context)

    return router


def _credentials_router(context: "Context") -> Router:
    router = Router("iamcredentials")
    service = context.iam

    @router.post("/v1/projects/-/serviceAccounts/{email}:generateAccessToken")
    async def generate_access_token(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.generate_access_token(params["email"], body.get("scope", [])))

    @router.post("/v1/projects/-/serviceAccounts/{email}:generateIdToken")
    async def generate_id_token(request: Request, params: dict[str, str]) -> Response:
        del request
        token = service.generate_access_token(params["email"], [])
        return json_response({"token": token["accessToken"]})

    return router
