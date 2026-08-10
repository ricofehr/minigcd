"""BigQuery Reservation v1 routes."""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.requests import Request
from starlette.responses import Response

from ....domain.errors import NotFound
from ..envelope import json_response
from ..router import Router, read_json

if TYPE_CHECKING:
    from ....context import Context

LOCATION = "/v1/projects/{project}/locations/{location}"


def build(context: "Context") -> list[Router]:
    router = Router("bigqueryreservation")
    service = context.bigqueryreservation

    @router.get(f"{LOCATION}:searchAllAssignments")
    async def search_all_assignments(request: Request, params: dict[str, str]) -> Response:
        del params
        return json_response(service.search_all_assignments(request.query_params.get("query", "")))

    @router.post("/v1/{name=**}:move")
    async def move_assignment(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.move_assignment(params["name"], body))

    # --- assignments --------------------------------------------------------------------
    @router.post("/v1/{parent=**}/assignments")
    async def create_assignment(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        assignment_id = request.query_params.get("assignmentId", "")
        return json_response(service.create_assignment(params["parent"], assignment_id, body))

    @router.get("/v1/{parent=**}/assignments")
    async def list_assignments(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_assignments(params["parent"]))

    # --- reservations and capacity commitments -------------------------------------------
    @router.post(f"{LOCATION}/reservations")
    async def create_reservation(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        context.ensure_project(params["project"])
        return json_response(
            service.create_reservation(
                params["project"],
                params["location"],
                request.query_params.get("reservationId", ""),
                body,
            )
        )

    @router.get(f"{LOCATION}/reservations")
    async def list_reservations(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_reservations(_parent(params)))

    @router.post(f"{LOCATION}/capacityCommitments")
    async def create_capacity_commitment(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        context.ensure_project(params["project"])
        return json_response(
            service.create_capacity_commitment(
                params["project"],
                params["location"],
                request.query_params.get("capacityCommitmentId", ""),
                body,
            )
        )

    @router.get(f"{LOCATION}/capacityCommitments")
    async def list_capacity_commitments(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_capacity_commitments(_parent(params)))

    # --- catch-all get, patch and delete -------------------------------------------------
    @router.get("/v1/{name=**}")
    async def get_resource(request: Request, params: dict[str, str]) -> Response:
        del request
        name = params["name"]
        if "/capacityCommitments/" in name:
            return json_response(service.get_capacity_commitment(name))
        if "/reservations/" in name:
            return json_response(service.get_reservation(name))
        raise NotFound(f"{name!r} is not a BigQuery Reservation resource.")

    @router.patch("/v1/{name=**}")
    async def patch_resource(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        name = params["name"]
        if "/capacityCommitments/" in name:
            return json_response(service.patch_capacity_commitment(name, body))
        return json_response(service.patch_reservation(name, body))

    @router.delete("/v1/{name=**}")
    async def delete_resource(request: Request, params: dict[str, str]) -> Response:
        del request
        name = params["name"]
        if "/assignments/" in name:
            return json_response(service.delete_assignment(name))
        if "/capacityCommitments/" in name:
            return json_response(service.delete_capacity_commitment(name))
        return json_response(service.delete_reservation(name))

    return [router]


def _parent(params: dict[str, str]) -> str:
    return f"projects/{params['project']}/locations/{params['location']}"
