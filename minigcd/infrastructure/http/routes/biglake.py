"""Lakehouse for Apache Iceberg (BigLake) v1 routes."""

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
    router = Router("biglake")
    service = context.biglake

    @router.post("/v1/{name=**}:rename")
    async def rename_table(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.rename_table(params["name"], body))

    # --- collections --------------------------------------------------------------------
    @router.post("/v1/projects/{project}/locations/{location}/catalogs")
    async def create_catalog(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        context.ensure_project(params["project"])
        return json_response(
            service.create_catalog(
                params["project"],
                params["location"],
                request.query_params.get("catalogId", ""),
                body,
            )
        )

    @router.get("/v1/projects/{project}/locations/{location}/catalogs")
    async def list_catalogs(request: Request, params: dict[str, str]) -> Response:
        del request
        parent = f"projects/{params['project']}/locations/{params['location']}"
        return json_response(service.list_catalogs(parent))

    @router.post("/v1/{parent=**}/databases")
    async def create_database(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        database_id = request.query_params.get("databaseId", "")
        return json_response(service.create_database(params["parent"], database_id, body))

    @router.get("/v1/{parent=**}/databases")
    async def list_databases(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_databases(params["parent"]))

    @router.post("/v1/{parent=**}/tables")
    async def create_table(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        table_id = request.query_params.get("tableId", "")
        return json_response(service.create_table(params["parent"], table_id, body))

    @router.get("/v1/{parent=**}/tables")
    async def list_tables(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_tables(params["parent"]))

    # --- catch-all get, patch and delete -------------------------------------------------
    @router.get("/v1/{name=**}")
    async def get_resource(request: Request, params: dict[str, str]) -> Response:
        del request
        name = params["name"]
        getters = {
            "catalogs": service.get_catalog,
            "databases": service.get_database,
            "tables": service.get_table,
        }
        return json_response(_dispatch(getters, name)(name))

    @router.patch("/v1/{name=**}")
    async def patch_resource(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        name = params["name"]
        patchers = {"databases": service.patch_database, "tables": service.patch_table}
        return json_response(_dispatch(patchers, name)(name, body))

    @router.delete("/v1/{name=**}")
    async def delete_resource(request: Request, params: dict[str, str]) -> Response:
        del request
        name = params["name"]
        deleters = {
            "catalogs": service.delete_catalog,
            "databases": service.delete_database,
            "tables": service.delete_table,
        }
        return json_response(_dispatch(deleters, name)(name))

    return [router]


def _dispatch(handlers: dict[str, Callable[..., Any]], name: str) -> Callable[..., Any]:
    parts = name.strip("/").split("/")
    handler = handlers.get(parts[-2] if len(parts) >= 2 else "")
    if handler is None:
        raise NotFound(f"{name!r} is not a Lakehouse resource.")
    return handler
