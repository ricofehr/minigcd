"""Workforce and Workload Identity Federation routes, registered onto the IAM router.

The two families sit at different roots — workforce pools are organization-scoped and live at
``/v1/locations/global/workforcePools``, workload identity pools are project-scoped at
``/v1/projects/{p}/locations/global/workloadIdentityPools`` — and the Terraform provider
reaches them through two *different* endpoint arguments. See ``domain/catalog.py``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.requests import Request
from starlette.responses import Response

from ..envelope import json_response
from ..router import Router, read_json

if TYPE_CHECKING:
    from ....context import Context

WORKFORCE = "/v1/locations/{location}/workforcePools"
WORKLOAD = "/v1/projects/{project}/locations/{location}/workloadIdentityPools"


def register(router: Router, context: "Context") -> None:
    service = context.iam

    # --- workforce pools ----------------------------------------------------------------
    @router.post(f"{WORKFORCE}/{{pool}}:undelete")
    async def undelete_workforce_pool(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.undelete_workforce_pool(_workforce(params)))

    @router.post(f"{WORKFORCE}/{{pool}}/providers")
    async def create_workforce_provider(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        provider_id = request.query_params.get("workforcePoolProviderId", "")
        return json_response(
            service.create_workforce_provider(_workforce(params), provider_id, body)
        )

    @router.post(f"{WORKFORCE}/{{pool}}/providers/{{provider}}:undelete")
    async def undelete_workforce_provider(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.undelete_workforce_provider(_workforce_provider(params)))

    @router.get(f"{WORKFORCE}/{{pool}}/providers")
    async def list_workforce_providers(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_workforce_providers(_workforce(params)))

    @router.get(f"{WORKFORCE}/{{pool}}/providers/{{provider}}")
    async def get_workforce_provider(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_workforce_provider(_workforce_provider(params)))

    @router.patch(f"{WORKFORCE}/{{pool}}/providers/{{provider}}")
    async def patch_workforce_provider(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.patch_workforce_provider(_workforce_provider(params), body))

    @router.delete(f"{WORKFORCE}/{{pool}}/providers/{{provider}}")
    async def delete_workforce_provider(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.delete_workforce_provider(_workforce_provider(params)))

    @router.post(WORKFORCE)
    async def create_workforce_pool(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        pool_id = request.query_params.get("workforcePoolId", "")
        return json_response(service.create_workforce_pool(params["location"], pool_id, body))

    @router.get(WORKFORCE)
    async def list_workforce_pools(request: Request, params: dict[str, str]) -> Response:
        parent = request.query_params.get("parent", "")
        return json_response(service.list_workforce_pools(parent, params["location"]))

    @router.get(f"{WORKFORCE}/{{pool}}")
    async def get_workforce_pool(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_workforce_pool(_workforce(params)))

    @router.patch(f"{WORKFORCE}/{{pool}}")
    async def patch_workforce_pool(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.patch_workforce_pool(_workforce(params), body))

    @router.delete(f"{WORKFORCE}/{{pool}}")
    async def delete_workforce_pool(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.delete_workforce_pool(_workforce(params)))

    # --- workload identity pools --------------------------------------------------------
    # The custom methods come first: ``{pool}`` would otherwise swallow the ``:method`` suffix.
    @router.post(f"{WORKLOAD}/{{pool}}:undelete")
    async def undelete_workload_pool(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.undelete_workload_pool(_workload(params)))

    @router.get(f"{WORKLOAD}/{{pool}}:listAttestationRules")
    async def list_attestation_rules(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_attestation_rules(_workload(params)))

    @router.post(f"{WORKLOAD}/{{pool}}/providers")
    async def create_workload_provider(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        provider_id = request.query_params.get("workloadIdentityPoolProviderId", "")
        return json_response(service.create_workload_provider(_workload(params), provider_id, body))

    @router.post(f"{WORKLOAD}/{{pool}}/providers/{{provider}}:undelete")
    async def undelete_workload_provider(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.undelete_workload_provider(_workload_provider(params)))

    @router.get(f"{WORKLOAD}/{{pool}}/providers")
    async def list_workload_providers(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_workload_providers(_workload(params)))

    @router.get(f"{WORKLOAD}/{{pool}}/providers/{{provider}}")
    async def get_workload_provider(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_workload_provider(_workload_provider(params)))

    @router.patch(f"{WORKLOAD}/{{pool}}/providers/{{provider}}")
    async def patch_workload_provider(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.patch_workload_provider(_workload_provider(params), body))

    @router.delete(f"{WORKLOAD}/{{pool}}/providers/{{provider}}")
    async def delete_workload_provider(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.delete_workload_provider(_workload_provider(params)))

    @router.post(WORKLOAD)
    async def create_workload_pool(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        context.ensure_project(params["project"])
        pool_id = request.query_params.get("workloadIdentityPoolId", "")
        return json_response(
            service.create_workload_pool(params["project"], params["location"], pool_id, body)
        )

    @router.get(WORKLOAD)
    async def list_workload_pools(request: Request, params: dict[str, str]) -> Response:
        del request
        parent = f"projects/{params['project']}/locations/{params['location']}"
        return json_response(service.list_workload_pools(parent))

    @router.get(f"{WORKLOAD}/{{pool}}")
    async def get_workload_pool(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_workload_pool(_workload(params)))

    @router.patch(f"{WORKLOAD}/{{pool}}")
    async def patch_workload_pool(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.patch_workload_pool(_workload(params), body))

    @router.delete(f"{WORKLOAD}/{{pool}}")
    async def delete_workload_pool(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.delete_workload_pool(_workload(params)))


def _workforce(params: dict[str, str]) -> str:
    return f"locations/{params['location']}/workforcePools/{params['pool']}"


def _workforce_provider(params: dict[str, str]) -> str:
    return f"{_workforce(params)}/providers/{params['provider']}"


def _workload(params: dict[str, str]) -> str:
    return (
        f"projects/{params['project']}/locations/{params['location']}"
        f"/workloadIdentityPools/{params['pool']}"
    )


def _workload_provider(params: dict[str, str]) -> str:
    return f"{_workload(params)}/providers/{params['provider']}"
