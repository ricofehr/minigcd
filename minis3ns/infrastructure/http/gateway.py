"""The single-port ASGI gateway.

Dispatch differs from an AWS emulator: there is no signed credential scope to read, so the
service is identified by the ``Host`` header (transparent mode) or by the URL path
(endpoint-override mode). See ``minis3ns.domain.catalog`` for the two path shapes.
"""

from __future__ import annotations

import logging

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from ...application.parity import ParityMode
from ...context import Context, build_context
from ...domain import catalog
from ...domain.errors import ApiError, NotFound, NotImplementedYet
from .envelope import error_response
from .internal import build_internal_routes
from .routes import build_routers

logger = logging.getLogger("minis3ns.gateway")

UNGATED_SERVICES = frozenset({"serviceusage", "cloudresourcemanager", "sts", "iamcredentials"})
"""Services exempt from the Service Usage gate — gating them would be a deadlock."""


class Gateway:
    """Resolves the target service, then delegates to that service's route table."""

    def __init__(self, context: Context):
        self.context = context
        self.routers = build_routers(context)
        # Late binding, not constructor injection: the routers are built *from* the context
        # the discovery service lives in, so passing them in at construction is a cycle.
        context.discovery.bind_routes(
            {key: router.templates for key, router in self.routers.items()}
        )

    def resolve(self, request: Request) -> tuple[catalog.ServiceDescriptor, str]:
        """Return the target service and the native path, or raise."""
        path = request.url.path
        host = request.headers.get("host", "")

        service = catalog.resolve_host(host, self.context.deps.universe)
        if service is not None:
            return service, path

        resolved = catalog.resolve_path(path)
        if resolved is None:
            raise NotFound(
                f"No S3NS service matches {path!r}. Use '/<service>/<version>/...' or run "
                "'minis3ns catalog' to list the routable services."
            )
        return resolved

    async def dispatch(self, request: Request) -> Response:
        service, native_path = self.resolve(request)

        if not service.is_emulated:
            raise NotImplementedYet(
                f"{service.title} is in the Cloud de Confiance catalog but not yet emulated by "
                f"minis3ns. Track it at https://github.com/ricofehr/minis3ns/issues."
            )

        router = self.routers.get(service.key)
        if router is None:
            raise NotImplementedYet(f"{service.title} has no route table registered.")

        matched = router.match(request.method, native_path)
        if matched is None:
            raise NotFound(
                f"{request.method} {native_path} is not implemented for {service.title}."
            )

        handler, params = matched
        self._check_service_enabled(service, request, params)
        return await handler(request, params)

    def _check_service_enabled(
        self, service: catalog.ServiceDescriptor, request: Request, params: dict[str, str]
    ) -> None:
        """Apply the Service Usage parity rule when the request names a project.

        The project appears in the path for most APIs, inside a whole resource name for the
        ``{name=**}`` routes, in a ``?project=`` query parameter for Cloud Storage and in
        ``?projectId=`` for Storage Transfer, so all are consulted. Requests that name no
        project cannot be gated, and gating Service Usage itself would make a disabled API
        impossible to re-enable.
        """
        if service.key in UNGATED_SERVICES:
            return
        project_id = (
            params.get("project")
            or _project_of_resource(params)
            or request.query_params.get("project", "")
            or request.query_params.get("projectId", "")
        )
        if not project_id or project_id == "-":
            return
        self.context.require_service_enabled(project_id, service)


def create_app(context: Context | None = None) -> Starlette:
    context = context or build_context()
    gateway = Gateway(context)

    async def catch_all(request: Request) -> Response:
        return await gateway.dispatch(request)

    async def on_api_error(request: Request, exception: Exception) -> Response:
        error = exception if isinstance(exception, ApiError) else ApiError(str(exception))
        logger.info("%s %s -> %s", request.method, request.url.path, error.status)
        return error_response(error)

    routes = [
        *build_internal_routes(context, gateway),
        Route(
            "/{path:path}",
            catch_all,
            methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"],
        ),
    ]

    app = Starlette(routes=routes, exception_handlers={ApiError: on_api_error})
    app.state.context = context
    app.state.gateway = gateway
    _log_startup(context)
    return app


def _log_startup(context: Context) -> None:
    universe = context.deps.universe
    emulated = ", ".join(service.key for service in catalog.emulated())
    logger.info(
        "minis3ns ready — universe=%s region=%s parity=%s",
        universe.api_domain,
        universe.region,
        context.settings.parity.value,
    )
    logger.info("emulated services: %s", emulated)
    if context.settings.parity is not ParityMode.STRICT:
        logger.warning(
            "parity=%s: S3NS restrictions will not fail requests",
            context.settings.parity.value,
        )


def _project_of_resource(params: dict[str, str]) -> str:
    """``projects/p/...`` in a ``{name=**}``, ``{parent=**}`` or ``{resource=**}`` capture."""
    for key in ("name", "parent", "resource"):
        parts = params.get(key, "").split("/")
        if len(parts) > 1 and parts[0] == "projects":
            return parts[1]
    return ""
