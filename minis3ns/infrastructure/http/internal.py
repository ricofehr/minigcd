"""The ``/_minis3ns/*`` control plane: health, reset, catalog and seeding, for tests."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from ... import __version__
from ...domain import catalog
from .envelope import json_response

if TYPE_CHECKING:
    from ...context import Context
    from .gateway import Gateway

INTERNAL_PREFIX = "/_minis3ns"

DEFAULT_SEED_PROJECT = "s3ns:minis3ns-demo"
"""Project ids are 6-30 characters once the universe prefix is stripped, so not ``demo``."""


def build_internal_routes(context: "Context", gateway: "Gateway") -> list[Route]:
    async def health(request: Request) -> Response:
        del request
        universe = context.deps.universe
        return json_response(
            {
                "status": "ok",
                "version": __version__,
                "universe": {
                    "apiDomain": universe.api_domain,
                    "webDomain": universe.web_domain,
                    "region": universe.region,
                    "zones": list(universe.zone_names),
                    "projectPrefix": universe.project_prefix,
                },
                "parity": context.settings.parity.value,
                "persist": context.settings.persist,
                "transparent": context.settings.transparent,
                "services": {
                    "emulated": [service.key for service in catalog.emulated()],
                    "planned": [
                        service.key for service in catalog.CATALOG if not service.is_emulated
                    ],
                },
            }
        )

    async def reset(request: Request) -> Response:
        del request
        context.reset()
        return json_response({"status": "reset"})

    async def catalog_view(request: Request) -> Response:
        del request
        universe = context.deps.universe
        return json_response(
            {
                "services": [
                    {
                        "key": service.key,
                        "title": service.title,
                        "category": service.category,
                        "availability": service.availability.value,
                        "endpoint": service.service_name(universe),
                        "syntheticRoot": service.synthetic_root,
                        "versions": list(service.versions),
                        "terraformEndpoint": service.terraform_endpoint,
                        "gcloudOverride": service.gcloud_override,
                        "alsoServes": [
                            product.title for product in catalog.products_served_by(service.key)
                        ],
                    }
                    for service in catalog.CATALOG
                ],
                # Catalogued products that are not APIs of their own: either another API
                # serves them (Cloud Armor is Compute Engine) or they have no API at all.
                "products": [
                    {
                        "title": product.title,
                        "category": product.category,
                        "servedBy": product.served_by,
                    }
                    for product in catalog.PRODUCTS
                ],
            }
        )

    async def routes_view(request: Request) -> Response:
        del request
        return json_response(
            {
                key: [f"{method} {template}" for method, template in router.templates]
                for key, router in gateway.routers.items()
            }
        )

    async def seed(request: Request) -> Response:
        body: dict[str, Any] = {}
        if await request.body():
            body = await request.json()
        project_id = body.get("projectId", DEFAULT_SEED_PROJECT)
        context.ensure_project(project_id)
        account = context.iam.create_service_account(
            project_id, {"accountId": body.get("accountId", "minis3ns-dev")}
        )
        return json_response(
            {
                "project": context.resourcemanager.get_project(project_id),
                "serviceAccount": account,
                "credentials": context.iam.build_key_file(account),
            }
        )

    return [
        Route(f"{INTERNAL_PREFIX}/health", health, methods=["GET"]),
        Route(f"{INTERNAL_PREFIX}/reset", reset, methods=["POST"]),
        Route(f"{INTERNAL_PREFIX}/catalog", catalog_view, methods=["GET"]),
        Route(f"{INTERNAL_PREFIX}/routes", routes_view, methods=["GET"]),
        Route(f"{INTERNAL_PREFIX}/seed", seed, methods=["POST"]),
    ]
