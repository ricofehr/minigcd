"""Service Directory v1 routes."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable

from starlette.requests import Request
from starlette.responses import Response

from ....domain.errors import NotFound
from ..envelope import json_response
from ..router import Router, read_json

if TYPE_CHECKING:
    from ....context import Context


def build(context: "Context") -> list[Router]:
    router = Router("servicedirectory")
    service = context.servicedirectory

    # --- custom methods and IAM ---------------------------------------------------------
    @router.post("/v1/{name=**}:resolve")
    async def resolve(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.resolve_service(params["name"], body))

    @router.post("/v1/{resource=**}:getIamPolicy")
    async def get_iam_policy(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_iam_policy(params["resource"]))

    @router.post("/v1/{resource=**}:setIamPolicy")
    async def set_iam_policy(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.set_iam_policy(params["resource"], body))

    @router.post("/v1/{resource=**}:testIamPermissions")
    async def test_iam_permissions(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.test_iam_permissions(params["resource"], body.get("permissions", []))
        )

    # --- collections --------------------------------------------------------------------
    @router.post("/v1/projects/{project}/locations/{location}/namespaces")
    async def create_namespace(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        context.ensure_project(params["project"])
        return json_response(
            service.create_namespace(
                params["project"],
                params["location"],
                request.query_params.get("namespaceId", ""),
                body,
            )
        )

    @router.get("/v1/projects/{project}/locations/{location}/namespaces")
    async def list_namespaces(request: Request, params: dict[str, str]) -> Response:
        del request
        parent = f"projects/{params['project']}/locations/{params['location']}"
        return json_response(service.list_namespaces(parent))

    @router.post("/v1/{parent=**}/services")
    async def create_service(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        service_id = request.query_params.get("serviceId", "")
        return json_response(service.create_service(params["parent"], service_id, body))

    @router.get("/v1/{parent=**}/services")
    async def list_services(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_services(params["parent"]))

    @router.post("/v1/{parent=**}/endpoints")
    async def create_endpoint(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        endpoint_id = request.query_params.get("endpointId", "")
        return json_response(service.create_endpoint(params["parent"], endpoint_id, body))

    @router.get("/v1/{parent=**}/endpoints")
    async def list_endpoints(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_endpoints(params["parent"]))

    # --- catch-all get, patch and delete -------------------------------------------------
    @router.get("/v1/{name=**}")
    async def get_resource(request: Request, params: dict[str, str]) -> Response:
        del request
        name = params["name"]
        return json_response(
            _dispatch(
                {
                    "namespaces": service.get_namespace,
                    "services": service.get_service,
                    "endpoints": service.get_endpoint,
                },
                name,
            )(name)
        )

    @router.patch("/v1/{name=**}")
    async def patch_resource(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        name = params["name"]
        patchers = {
            "namespaces": service.patch_namespace,
            "services": service.patch_service,
            "endpoints": service.patch_endpoint,
        }
        return json_response(_dispatch(patchers, name)(name, body))

    @router.delete("/v1/{name=**}")
    async def delete_resource(request: Request, params: dict[str, str]) -> Response:
        del request
        name = params["name"]
        deleters = {
            "namespaces": service.delete_namespace,
            "services": service.delete_service,
            "endpoints": service.delete_endpoint,
        }
        return json_response(_dispatch(deleters, name)(name))

    return [router]


def _dispatch(handlers: dict[str, Callable[..., Any]], name: str) -> Callable[..., Any]:
    parts = name.strip("/").split("/")
    handler = handlers.get(parts[-2] if len(parts) >= 2 else "")
    if handler is None:
        raise NotFound(f"{name!r} is not a Service Directory resource.")
    return handler
