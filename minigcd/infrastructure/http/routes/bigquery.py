"""BigQuery v2 routes."""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.requests import Request
from starlette.responses import Response

from ..envelope import json_response
from ..router import Router, read_json

if TYPE_CHECKING:
    from ....context import Context


def build(context: "Context") -> list[Router]:
    router = Router("bigquery")
    service = context.bigquery

    @router.post("/bigquery/v2/projects/{project}/queries")
    async def query(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        context.ensure_project(params["project"])
        return json_response(service.run_query(params["project"], body))

    @router.get("/bigquery/v2/projects/{project}/queries/{job}")
    async def get_query_results(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_query_results(params["project"], params["job"]))

    @router.post("/bigquery/v2/projects/{project}/jobs")
    async def insert_job(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        context.ensure_project(params["project"])
        return json_response(service.insert_job(params["project"], body))

    @router.get("/bigquery/v2/projects/{project}/jobs/{job}")
    async def get_job(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_job(params["project"], params["job"]))

    @router.post("/bigquery/v2/projects/{project}/datasets/{dataset}/tables/{table}/insertAll")
    async def insert_all(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.insert_all(
                params["project"], params["dataset"], params["table"], body.get("rows", [])
            )
        )

    @router.post("/bigquery/v2/projects/{project}/datasets/{dataset}/tables")
    async def create_table(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.create_table(params["project"], params["dataset"], body))

    @router.get("/bigquery/v2/projects/{project}/datasets/{dataset}/tables")
    async def list_tables(request: Request, params: dict[str, str]) -> Response:
        del request
        tables = service.list_tables(params["project"], params["dataset"])
        return json_response(
            {"kind": "bigquery#tableList", "tables": tables, "totalItems": len(tables)}
        )

    @router.get("/bigquery/v2/projects/{project}/datasets/{dataset}/tables/{table}")
    async def get_table(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.get_table(params["project"], params["dataset"], params["table"])
        )

    @router.delete("/bigquery/v2/projects/{project}/datasets/{dataset}/tables/{table}")
    async def delete_table(request: Request, params: dict[str, str]) -> Response:
        del request
        service.delete_table(params["project"], params["dataset"], params["table"])
        return Response(status_code=204)

    @router.post("/bigquery/v2/projects/{project}/datasets")
    async def create_dataset(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        context.ensure_project(params["project"])
        return json_response(service.create_dataset(params["project"], body))

    @router.get("/bigquery/v2/projects/{project}/datasets")
    async def list_datasets(request: Request, params: dict[str, str]) -> Response:
        del request
        datasets = service.list_datasets(params["project"])
        return json_response({"kind": "bigquery#datasetList", "datasets": datasets})

    @router.get("/bigquery/v2/projects/{project}/datasets/{dataset}")
    async def get_dataset(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_dataset(params["project"], params["dataset"]))

    @router.patch("/bigquery/v2/projects/{project}/datasets/{dataset}")
    async def patch_dataset(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.update_dataset(params["project"], params["dataset"], body))

    @router.put("/bigquery/v2/projects/{project}/datasets/{dataset}")
    async def put_dataset(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.update_dataset(params["project"], params["dataset"], body))

    @router.delete("/bigquery/v2/projects/{project}/datasets/{dataset}")
    async def delete_dataset(request: Request, params: dict[str, str]) -> Response:
        delete_contents = request.query_params.get("deleteContents", "").lower() == "true"
        service.delete_dataset(params["project"], params["dataset"], delete_contents)
        return Response(status_code=204)

    return [router]
