"""Route tables mapping Google REST URLs onto the application use cases."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..router import Router
from . import (
    apikeys,
    bigquery,
    compute,
    container,
    iam,
    observability,
    pubsub,
    resourcemanager,
    serviceusage,
    storage,
    sts,
)

if TYPE_CHECKING:
    from ....context import Context

BUILDERS = (
    resourcemanager.build,
    iam.build,
    sts.build,
    serviceusage.build,
    apikeys.build,
    compute.build,
    container.build,
    storage.build,
    pubsub.build,
    bigquery.build,
    observability.build,
)


def build_routers(context: "Context") -> dict[str, Router]:
    routers: dict[str, Router] = {}
    for builder in BUILDERS:
        for router in builder(context):
            routers[router.service_key] = router
    return routers
