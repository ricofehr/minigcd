"""Cloud DNS v1 routes."""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.requests import Request
from starlette.responses import Response

from ..envelope import json_response
from ..router import Router, read_json

if TYPE_CHECKING:
    from ....context import Context

ROOT = "/dns/v1/projects/{project}"
ZONE = f"{ROOT}/managedZones/{{zone}}"


def build(context: "Context") -> list[Router]:
    router = Router("dns")
    service = context.dns

    # --- record sets --------------------------------------------------------------------
    @router.get(f"{ZONE}/rrsets/{{name}}/{{type}}")
    async def get_record_set(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.get_record_set(
                params["project"], params["zone"], params["name"], params["type"]
            )
        )

    @router.patch(f"{ZONE}/rrsets/{{name}}/{{type}}")
    async def patch_record_set(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.patch_record_set(
                params["project"], params["zone"], params["name"], params["type"], body
            )
        )

    @router.delete(f"{ZONE}/rrsets/{{name}}/{{type}}")
    async def delete_record_set(request: Request, params: dict[str, str]) -> Response:
        del request
        service.delete_record_set(params["project"], params["zone"], params["name"], params["type"])
        return json_response({})

    @router.post(f"{ZONE}/rrsets")
    async def create_record_set(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.create_record_set(params["project"], params["zone"], body))

    @router.get(f"{ZONE}/rrsets")
    async def list_record_sets(request: Request, params: dict[str, str]) -> Response:
        return json_response(
            service.list_record_sets(
                params["project"],
                params["zone"],
                request.query_params.get("name", ""),
                request.query_params.get("type", ""),
            )
        )

    # --- changes ------------------------------------------------------------------------
    @router.post(f"{ZONE}/changes")
    async def create_change(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.create_change(params["project"], params["zone"], body))

    @router.get(f"{ZONE}/changes/{{change}}")
    async def get_change(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.get_change(params["project"], params["zone"], params["change"])
        )

    @router.get(f"{ZONE}/changes")
    async def list_changes(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_changes(params["project"], params["zone"]))

    # --- managed zones ------------------------------------------------------------------
    @router.post(f"{ROOT}/managedZones")
    async def create_zone(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        context.ensure_project(params["project"])
        return json_response(service.create_zone(params["project"], body))

    @router.get(f"{ROOT}/managedZones")
    async def list_zones(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_zones(params["project"]))

    @router.get(ZONE)
    async def get_zone(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_zone(params["project"], params["zone"]))

    @router.patch(ZONE)
    async def patch_zone(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.patch_zone(params["project"], params["zone"], body))

    @router.put(ZONE)
    async def update_zone(request: Request, params: dict[str, str]) -> Response:
        return await patch_zone(request, params)

    @router.delete(ZONE)
    async def delete_zone(request: Request, params: dict[str, str]) -> Response:
        del request
        service.delete_zone(params["project"], params["zone"])
        return json_response({})

    # --- response policies and their rules ----------------------------------------------
    @router.post(f"{ROOT}/responsePolicies/{{policy}}/rules")
    async def create_response_policy_rule(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.create_response_policy_rule(params["project"], params["policy"], body)
        )

    @router.get(f"{ROOT}/responsePolicies/{{policy}}/rules")
    async def list_response_policy_rules(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.list_response_policy_rules(params["project"], params["policy"])
        )

    @router.delete(f"{ROOT}/responsePolicies/{{policy}}/rules/{{rule}}")
    async def delete_response_policy_rule(request: Request, params: dict[str, str]) -> Response:
        del request
        service.delete_response_policy_rule(params["project"], params["policy"], params["rule"])
        return json_response({})

    @router.post(f"{ROOT}/responsePolicies")
    async def create_response_policy(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        context.ensure_project(params["project"])
        return json_response(service.create_response_policy(params["project"], body))

    @router.get(f"{ROOT}/responsePolicies")
    async def list_response_policies(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_response_policies(params["project"]))

    @router.get(f"{ROOT}/responsePolicies/{{policy}}")
    async def get_response_policy(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_response_policy(params["project"], params["policy"]))

    @router.delete(f"{ROOT}/responsePolicies/{{policy}}")
    async def delete_response_policy(request: Request, params: dict[str, str]) -> Response:
        del request
        service.delete_response_policy(params["project"], params["policy"])
        return json_response({})

    # --- server policies ----------------------------------------------------------------
    @router.post(f"{ROOT}/policies")
    async def create_policy(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        context.ensure_project(params["project"])
        return json_response(service.create_policy(params["project"], body))

    @router.get(f"{ROOT}/policies")
    async def list_policies(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_policies(params["project"]))

    @router.get(f"{ROOT}/policies/{{policy}}")
    async def get_policy(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_policy(params["project"], params["policy"]))

    @router.patch(f"{ROOT}/policies/{{policy}}")
    async def patch_policy(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.patch_policy(params["project"], params["policy"], body))

    @router.delete(f"{ROOT}/policies/{{policy}}")
    async def delete_policy(request: Request, params: dict[str, str]) -> Response:
        del request
        service.delete_policy(params["project"], params["policy"])
        return json_response({})

    return [router]
