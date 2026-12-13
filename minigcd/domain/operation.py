"""Long-running Operations.

Compute Engine returns one from every mutation, in a zonal, regional or global collection,
and the Terraform provider polls them until ``status: DONE`` — get the shape wrong and the
provider hangs rather than failing. GKE has its own, simpler, location-scoped variant.

The emulator does the work synchronously, so operations are born finished. That is a
fidelity choice, not laziness: a local emulator that made callers wait would slow every test
for no behavioural gain.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any


class OperationScope(Enum):
    ZONAL = "zone"
    REGIONAL = "region"
    GLOBAL = "global"


@dataclass(frozen=True)
class OperationTarget:
    """Where an operation lives and what it acted on."""

    scope: OperationScope
    location: str
    """Zone or region name; ignored for global operations."""

    project_id: str
    operation_type: str
    """``insert``, ``delete``, ``start``… as Compute Engine names them."""

    target_link: str
    target_id: str

    @property
    def collection_path(self) -> str:
        """``zones/u-france-east1-a`` / ``regions/u-france-east1`` / ``global``."""
        if self.scope is OperationScope.GLOBAL:
            return "global"
        return f"{self.scope.value}s/{self.location}"


def compute_operation(
    target: OperationTarget,
    name: str,
    self_link: str,
    started_at: str,
    user: str,
) -> dict[str, Any]:
    """A completed Compute Engine operation resource."""
    operation: dict[str, Any] = {
        "kind": "compute#operation",
        "id": target.target_id,
        "name": name,
        "operationType": target.operation_type,
        "targetLink": target.target_link,
        "targetId": target.target_id,
        "status": "DONE",
        "progress": 100,
        "user": user,
        "insertTime": started_at,
        "startTime": started_at,
        "endTime": started_at,
        "selfLink": self_link,
    }
    if target.scope is OperationScope.ZONAL:
        operation["zone"] = target.location
    elif target.scope is OperationScope.REGIONAL:
        operation["region"] = target.location
    return operation


def container_operation(
    name: str,
    operation_type: str,
    location: str,
    target_link: str,
    self_link: str,
    started_at: str,
) -> dict[str, Any]:
    """A completed GKE operation resource."""
    return {
        "name": name,
        "operationType": operation_type,
        "status": "DONE",
        "selfLink": self_link,
        "targetLink": target_link,
        "location": location,
        "startTime": started_at,
        "endTime": started_at,
    }


def done_operation(
    name: str,
    response: dict[str, Any],
    type_url: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """A finished ``google.longrunning.Operation``, as most Google APIs return from a mutation.

    ``type_url`` becomes ``response['@type']``: a client library decodes the response by it.
    The operation is never stored, because a caller that sees ``done`` does not poll it.
    """
    operation: dict[str, Any] = {
        "name": name,
        "done": True,
        "response": {"@type": type_url, **response} if type_url else response,
    }
    if metadata is not None:
        operation["metadata"] = metadata
    return operation
