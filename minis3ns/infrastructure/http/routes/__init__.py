"""Route tables mapping Google REST URLs onto the application use cases."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..router import Router
from . import (
    accessapproval,
    accesscontextmanager,
    apikeys,
    artifactregistry,
    biglake,
    bigquery,
    bigqueryreservation,
    cloudkms,
    cloudquotas,
    composer,
    compute,
    container,
    discovery,
    dns,
    essentialcontacts,
    file,
    iam,
    observability,
    orgpolicy,
    pubsub,
    resourcemanager,
    run,
    secretmanager,
    servicedirectory,
    serviceusage,
    sqladmin,
    storage,
    storagetransfer,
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
    cloudkms.build,
    sqladmin.build,
    artifactregistry.build,
    dns.build,
    servicedirectory.build,
    orgpolicy.build,
    accesscontextmanager.build,
    bigqueryreservation.build,
    accessapproval.build,
    biglake.build,
    discovery.build,
    secretmanager.build,
    essentialcontacts.build,
    cloudquotas.build,
    storagetransfer.build,
    file.build,
    composer.build,
    run.build,
)


def build_routers(context: "Context") -> dict[str, Router]:
    routers: dict[str, Router] = {}
    for builder in BUILDERS:
        for router in builder(context):
            routers[router.service_key] = router
    return routers
