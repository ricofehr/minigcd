"""Cloud Logging v2 and Cloud Monitoring v3 routes."""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.requests import Request
from starlette.responses import Response

from ..envelope import json_response
from ..router import Router, read_json

if TYPE_CHECKING:
    from ....context import Context


def build(context: "Context") -> list[Router]:
    return [_logging_router(context), _monitoring_router(context)]


def _logging_router(context: "Context") -> Router:
    router = Router("logging")
    service = context.logging

    @router.post("/v2/entries:write")
    async def write_entries(request: Request, params: dict[str, str]) -> Response:
        del params
        return json_response(service.write_entries(await read_json(request)))

    @router.post("/v2/entries:list")
    async def list_entries(request: Request, params: dict[str, str]) -> Response:
        del params
        body = await read_json(request)
        entries = service.list_entries(body.get("resourceNames", []), body.get("pageSize"))
        return json_response({"entries": entries})

    @router.get("/v2/projects/{project}/logs")
    async def list_logs(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response({"logNames": service.list_logs(f"projects/{params['project']}")})

    @router.delete("/v2/projects/{project}/logs/{log=**}")
    async def delete_log(request: Request, params: dict[str, str]) -> Response:
        del request
        service.delete_log(f"projects/{params['project']}/logs/{params['log']}")
        return json_response({})

    @router.post("/v2/projects/{project}/sinks")
    async def create_sink(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.create_sink(f"projects/{params['project']}", body))

    @router.get("/v2/projects/{project}/sinks")
    async def list_sinks(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response({"sinks": service.list_sinks(f"projects/{params['project']}")})

    @router.get("/v2/projects/{project}/sinks/{sink}")
    async def get_sink(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.get_sink(f"projects/{params['project']}/sinks/{params['sink']}")
        )

    @router.delete("/v2/projects/{project}/sinks/{sink}")
    async def delete_sink(request: Request, params: dict[str, str]) -> Response:
        del request
        service.delete_sink(f"projects/{params['project']}/sinks/{params['sink']}")
        return json_response({})

    return router


def _monitoring_router(context: "Context") -> Router:
    router = Router("monitoring")
    service = context.monitoring

    @router.post("/v3/projects/{project}/timeSeries")
    async def create_time_series(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        context.ensure_project(params["project"])
        return json_response(service.create_time_series(params["project"], body))

    @router.get("/v3/projects/{project}/timeSeries")
    async def list_time_series(request: Request, params: dict[str, str]) -> Response:
        series = service.list_time_series(params["project"], request.query_params.get("filter", ""))
        return json_response({"timeSeries": series, "unit": ""})

    @router.post("/v3/projects/{project}/metricDescriptors")
    async def create_metric_descriptor(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.create_metric_descriptor(params["project"], body))

    @router.get("/v3/projects/{project}/metricDescriptors")
    async def list_metric_descriptors(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            {"metricDescriptors": service.list_metric_descriptors(params["project"])}
        )

    @router.get("/v3/projects/{project}/metricDescriptors/{descriptor=**}")
    async def get_metric_descriptor(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_metric_descriptor(_descriptor_name(params)))

    @router.delete("/v3/projects/{project}/metricDescriptors/{descriptor=**}")
    async def delete_metric_descriptor(request: Request, params: dict[str, str]) -> Response:
        del request
        service.delete_metric_descriptor(_descriptor_name(params))
        return json_response({})

    @router.get("/v3/projects/{project}/monitoredResourceDescriptors")
    async def list_monitored_resources(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            {"resourceDescriptors": service.list_monitored_resource_descriptors(params["project"])}
        )

    return router


def _descriptor_name(params: dict[str, str]) -> str:
    return f"projects/{params['project']}/metricDescriptors/{params['descriptor']}"
