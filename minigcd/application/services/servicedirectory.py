"""Service Directory v1 — namespaces, services and endpoints.

The one method with behaviour rather than storage is ``services.resolve``, which returns the
service with its endpoints inlined; that is what a client actually calls at runtime, so it
resolves against the live endpoint list rather than a stored copy.
"""

from __future__ import annotations

from typing import Any

from ...domain.errors import AlreadyExists, InvalidArgument, NotFound
from ...domain.names import validate_gce_name
from ..payload import as_dict, as_int, as_str
from .base import IamPolicyMixin, ServiceDeps

NAMESPACES = "sd_namespaces"
SERVICES = "sd_services"
ENDPOINTS = "sd_endpoints"

MAX_RESOLVE_ENDPOINTS = 100


class ServiceDirectoryService(IamPolicyMixin):
    """Use cases for servicedirectory.s3nsapis.fr."""

    def __init__(self, deps: ServiceDeps):
        self.deps = deps

    # --- namespaces ---------------------------------------------------------------------

    def create_namespace(
        self, project_id: str, location: str, namespace_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self.deps.parity.check_location(location)
        validate_gce_name("namespace", namespace_id)
        name = f"projects/{project_id}/locations/{location}/namespaces/{namespace_id}"
        if self.deps.store.get(NAMESPACES, name) is not None:
            raise AlreadyExists(f"Namespace {name!r} already exists.")
        namespace = {
            "name": name,
            "labels": as_dict(payload, "labels"),
            "uid": self.deps.ids.next_id(),
            "createTime": self.deps.clock.now_rfc3339(),
            "updateTime": self.deps.clock.now_rfc3339(),
        }
        self.deps.store.put(NAMESPACES, name, namespace)
        return namespace

    def get_namespace(self, name: str) -> dict[str, Any]:
        namespace = self.deps.store.get(NAMESPACES, name)
        if namespace is None:
            raise NotFound(f"Namespace {name!r} not found.")
        return namespace

    def list_namespaces(self, parent: str) -> dict[str, Any]:
        return {
            "namespaces": [
                namespace
                for _, namespace in self.deps.store.scan(NAMESPACES, f"{parent}/namespaces/")
            ]
        }

    def patch_namespace(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        namespace = self.get_namespace(name)
        if "labels" in payload:
            namespace["labels"] = as_dict(payload, "labels")
        namespace["updateTime"] = self.deps.clock.now_rfc3339()
        self.deps.store.put(NAMESPACES, name, namespace)
        return namespace

    def delete_namespace(self, name: str) -> dict[str, Any]:
        self.get_namespace(name)
        self.deps.store.delete(NAMESPACES, name)
        for collection in (SERVICES, ENDPOINTS):
            for key, _ in list(self.deps.store.scan(collection, f"{name}/")):
                self.deps.store.delete(collection, key)
        return {}

    # --- services -----------------------------------------------------------------------

    def create_service(
        self, parent: str, service_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self.get_namespace(parent)
        validate_gce_name("service", service_id)
        name = f"{parent}/services/{service_id}"
        if self.deps.store.get(SERVICES, name) is not None:
            raise AlreadyExists(f"Service {name!r} already exists.")
        service = {
            "name": name,
            "annotations": as_dict(payload, "annotations"),
            "uid": self.deps.ids.next_id(),
            "createTime": self.deps.clock.now_rfc3339(),
            "updateTime": self.deps.clock.now_rfc3339(),
        }
        self.deps.store.put(SERVICES, name, service)
        return service

    def get_service(self, name: str) -> dict[str, Any]:
        service = self.deps.store.get(SERVICES, name)
        if service is None:
            raise NotFound(f"Service {name!r} not found.")
        return {**service, "endpoints": self._endpoints_of(name)}

    def list_services(self, parent: str) -> dict[str, Any]:
        return {
            "services": [
                service for _, service in self.deps.store.scan(SERVICES, f"{parent}/services/")
            ]
        }

    def patch_service(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        service = self.deps.store.get(SERVICES, name)
        if service is None:
            raise NotFound(f"Service {name!r} not found.")
        if "annotations" in payload:
            service["annotations"] = as_dict(payload, "annotations")
        service["updateTime"] = self.deps.clock.now_rfc3339()
        self.deps.store.put(SERVICES, name, service)
        return service

    def delete_service(self, name: str) -> dict[str, Any]:
        if self.deps.store.get(SERVICES, name) is None:
            raise NotFound(f"Service {name!r} not found.")
        self.deps.store.delete(SERVICES, name)
        for key, _ in list(self.deps.store.scan(ENDPOINTS, f"{name}/")):
            self.deps.store.delete(ENDPOINTS, key)
        return {}

    def resolve_service(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        """What a client calls at runtime: the service with its endpoints inlined."""
        limit = as_int(payload, "maxEndpoints", MAX_RESOLVE_ENDPOINTS) or MAX_RESOLVE_ENDPOINTS
        service = self.get_service(name)
        return {"service": {**service, "endpoints": service["endpoints"][:limit]}}

    # --- endpoints ----------------------------------------------------------------------

    def create_endpoint(
        self, parent: str, endpoint_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        if self.deps.store.get(SERVICES, parent) is None:
            raise NotFound(f"Service {parent!r} not found.")
        validate_gce_name("endpoint", endpoint_id)
        name = f"{parent}/endpoints/{endpoint_id}"
        if self.deps.store.get(ENDPOINTS, name) is not None:
            raise AlreadyExists(f"Endpoint {name!r} already exists.")
        port = as_int(payload, "port")
        if port and not 1 <= port <= 65535:
            raise InvalidArgument(f"Field 'port' must be between 1 and 65535, got {port}.")
        endpoint = {
            "name": name,
            "address": as_str(payload, "address"),
            "port": port,
            "annotations": as_dict(payload, "annotations"),
            "network": as_str(payload, "network"),
            "uid": self.deps.ids.next_id(),
            "createTime": self.deps.clock.now_rfc3339(),
            "updateTime": self.deps.clock.now_rfc3339(),
        }
        self.deps.store.put(ENDPOINTS, name, endpoint)
        return endpoint

    def get_endpoint(self, name: str) -> dict[str, Any]:
        endpoint = self.deps.store.get(ENDPOINTS, name)
        if endpoint is None:
            raise NotFound(f"Endpoint {name!r} not found.")
        return endpoint

    def list_endpoints(self, parent: str) -> dict[str, Any]:
        return {"endpoints": self._endpoints_of(parent)}

    def patch_endpoint(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        endpoint = self.get_endpoint(name)
        for field in ("address", "network"):
            if field in payload:
                endpoint[field] = as_str(payload, field)
        if "port" in payload:
            endpoint["port"] = as_int(payload, "port")
        if "annotations" in payload:
            endpoint["annotations"] = as_dict(payload, "annotations")
        endpoint["updateTime"] = self.deps.clock.now_rfc3339()
        self.deps.store.put(ENDPOINTS, name, endpoint)
        return endpoint

    def delete_endpoint(self, name: str) -> dict[str, Any]:
        self.get_endpoint(name)
        self.deps.store.delete(ENDPOINTS, name)
        return {}

    def _endpoints_of(self, service_name: str) -> list[dict[str, Any]]:
        return [
            endpoint
            for _, endpoint in self.deps.store.scan(ENDPOINTS, f"{service_name}/endpoints/")
        ]
