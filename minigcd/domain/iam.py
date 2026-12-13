"""IAM policy model, shared by every resource that exposes get/set/testIamPermissions."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .errors import InvalidArgument

ROLE_PERMISSIONS: dict[str, tuple[str, ...]] = {
    "roles/owner": ("*",),
    "roles/editor": ("*",),
    "roles/viewer": ("*.get", "*.list"),
    "roles/storage.admin": ("storage.*",),
    "roles/storage.objectViewer": ("storage.objects.get", "storage.objects.list"),
    "roles/pubsub.admin": ("pubsub.*",),
    "roles/pubsub.publisher": ("pubsub.topics.publish",),
    "roles/pubsub.subscriber": ("pubsub.subscriptions.consume",),
    "roles/bigquery.admin": ("bigquery.*",),
    "roles/bigquery.dataViewer": ("bigquery.tables.get", "bigquery.tables.list"),
    "roles/logging.logWriter": ("logging.logEntries.create",),
    "roles/monitoring.metricWriter": ("monitoring.timeSeries.create",),
}


@dataclass(frozen=True)
class Binding:
    role: str
    members: tuple[str, ...]

    def to_api(self) -> dict[str, Any]:
        return {"role": self.role, "members": list(self.members)}


@dataclass
class IamPolicy:
    bindings: list[Binding] = field(default_factory=list)
    etag: str = "ACAB"
    version: int = 1

    @classmethod
    def from_api(cls, payload: dict[str, Any]) -> IamPolicy:
        bindings = []
        for raw in payload.get("bindings", []):
            role = raw.get("role")
            if not role:
                raise InvalidArgument("Policy bindings must each specify a role.")
            bindings.append(Binding(role=role, members=tuple(raw.get("members", []))))
        return cls(
            bindings=bindings,
            etag=payload.get("etag", "ACAB"),
            version=int(payload.get("version", 1)),
        )

    def to_api(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "etag": self.etag,
            "bindings": [binding.to_api() for binding in self.bindings],
        }

    def roles_of(self, member: str) -> set[str]:
        return {b.role for b in self.bindings if member in b.members or "allUsers" in b.members}

    def permits(self, member: str, permission: str) -> bool:
        return any(_role_grants(role, permission) for role in self.roles_of(member))


def _role_grants(role: str, permission: str) -> bool:
    for pattern in ROLE_PERMISSIONS.get(role, ()):
        if pattern == "*" or _glob(pattern, permission):
            return True
    return False


def _glob(pattern: str, value: str) -> bool:
    if pattern.endswith("*"):
        return value.startswith(pattern[:-1])
    if pattern.startswith("*"):
        return value.endswith(pattern[1:])
    return pattern == value
