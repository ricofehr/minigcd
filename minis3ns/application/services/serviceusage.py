"""Service Usage v1 — and the gate the rest of the emulator checks before serving a call.

On real S3NS an API must be enabled on the project before it answers. Reproducing that is
one of the parity rules, so this service is not just CRUD: it owns the enablement state
every other service consults.
"""

from __future__ import annotations

from typing import Any

from ...domain import catalog
from ...domain.errors import InvalidArgument
from .base import ServiceDeps

ENABLED_SERVICES = "enabled_services"

DEFAULT_ENABLED = (
    "cloudresourcemanager",
    "serviceusage",
    "iam",
    "iamcredentials",
    "sts",
)
"""Enabled on project creation, mirroring the APIs Google turns on for a new project."""


def _default_services() -> tuple[catalog.ServiceDescriptor, ...]:
    return tuple(
        service for service in (catalog.get(key) for key in DEFAULT_ENABLED) if service is not None
    )


class ServiceUsageService:
    def __init__(self, deps: ServiceDeps):
        self.deps = deps

    def _key(self, project_id: str, service_name: str) -> str:
        return f"{project_id}/{service_name}"

    def bootstrap_project(self, project_id: str, enable_all: bool = False) -> None:
        """Enable the starter APIs for a new project.

        ``enable_all`` is for projects the emulator auto-created because a request happened to
        name one — see ``Context.ensure_project`` for why those differ from explicit ones.
        """
        services = catalog.emulated() if enable_all else _default_services()
        for service in services:
            self.enable(project_id, service.service_name(self.deps.universe))

    def enable(self, project_id: str, service_name: str) -> dict[str, Any]:
        service = catalog.by_service_name(service_name, self.deps.universe)
        self.deps.parity.check_service_available(service, service_name)
        record = {
            "name": f"projects/{project_id}/services/{service_name}",
            "state": "ENABLED",
            "parent": f"projects/{project_id}",
            "config": {"name": service_name, "title": service.title if service else service_name},
        }
        self.deps.store.put(ENABLED_SERVICES, self._key(project_id, service_name), record)
        return record

    def disable(self, project_id: str, service_name: str) -> dict[str, Any]:
        self.deps.store.delete(ENABLED_SERVICES, self._key(project_id, service_name))
        return {
            "name": f"projects/{project_id}/services/{service_name}",
            "state": "DISABLED",
            "parent": f"projects/{project_id}",
        }

    def get(self, project_id: str, service_name: str) -> dict[str, Any]:
        record = self.deps.store.get(ENABLED_SERVICES, self._key(project_id, service_name))
        if record is not None:
            return record
        return {
            "name": f"projects/{project_id}/services/{service_name}",
            "state": "DISABLED",
            "parent": f"projects/{project_id}",
            "config": {"name": service_name},
        }

    def is_enabled(self, project_id: str, service_name: str) -> bool:
        return (
            self.deps.store.get(ENABLED_SERVICES, self._key(project_id, service_name)) is not None
        )

    def list(self, project_id: str, state_filter: str | None = None) -> list[dict[str, Any]]:
        if state_filter and state_filter.upper().endswith("DISABLED"):
            enabled = {
                record["config"]["name"]
                for _, record in self.deps.store.scan(ENABLED_SERVICES, f"{project_id}/")
            }
            return [
                self.get(project_id, service.service_name(self.deps.universe))
                for service in catalog.CATALOG
                if service.service_name(self.deps.universe) not in enabled
            ]
        return [record for _, record in self.deps.store.scan(ENABLED_SERVICES, f"{project_id}/")]

    def batch_enable(self, project_id: str, service_names: list[str]) -> list[dict[str, Any]]:
        if not service_names:
            raise InvalidArgument("Field 'serviceIds' must not be empty.")
        return [self.enable(project_id, name) for name in service_names]
