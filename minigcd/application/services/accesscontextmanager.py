"""Access Context Manager v1 — access policies, access levels and service perimeters.

This is the API behind VPC Service Controls, and Cloud de Confiance narrows it more than most:
no standalone access levels, no custom (CEL) access levels, no perimeter bridges, and only
twenty services a perimeter can restrict. Ingress and egress rules also cannot name a service
method, a service account, an identity group or a VPC network.
https://documentation.s3ns.fr/vpc-service-controls/docs/tpc-differences

Mutations return a long-running Operation, already ``done`` — see ``domain.operation`` for why
the emulator finishes them synchronously.
"""

from __future__ import annotations

from typing import Any

from ...domain.errors import AlreadyExists, InvalidArgument, NotFound
from ...domain.operation import done_operation
from ..payload import as_dict, as_dict_list, as_enum, as_list, as_str
from .base import ServiceDeps

POLICIES = "acm_access_policies"
LEVELS = "acm_access_levels"
PERIMETERS = "acm_service_perimeters"

DEFAULT_PERIMETER_TYPE = "PERIMETER_TYPE_REGULAR"

PERIMETER_TYPE_BY_NUMBER = {0: "PERIMETER_TYPE_REGULAR", 1: "PERIMETER_TYPE_BRIDGE"}
"""The generated clients ask for ``$alt=json;enum-encoding=int``; see ``payload.as_enum``."""


class AccessContextManagerService:
    """Use cases for accesscontextmanager.s3nsapis.fr."""

    def __init__(self, deps: ServiceDeps):
        self.deps = deps

    # --- access policies ----------------------------------------------------------------

    def create_access_policy(self, payload: dict[str, Any]) -> dict[str, Any]:
        parent = as_str(payload, "parent")
        if not parent.startswith("organizations/"):
            raise InvalidArgument(
                "Field 'parent' must name an organization, e.g. 'organizations/123'."
            )
        policy_id = self.deps.ids.next_id()[:18].replace("-", "")
        name = f"accessPolicies/{policy_id}"
        policy = {
            "name": name,
            "parent": parent,
            "title": as_str(payload, "title"),
            "scopes": as_list(payload, "scopes"),
            "etag": self.deps.ids.next_id()[:8],
        }
        self.deps.store.put(POLICIES, name, policy)
        return _operation(name, policy)

    def get_access_policy(self, name: str) -> dict[str, Any]:
        policy = self.deps.store.get(POLICIES, name)
        if policy is None:
            raise NotFound(f"Access policy {name!r} not found.")
        return policy

    def list_access_policies(self, parent: str) -> dict[str, Any]:
        policies = [
            policy
            for _, policy in self.deps.store.scan(POLICIES)
            if not parent or policy["parent"] == parent
        ]
        return {"accessPolicies": policies}

    def patch_access_policy(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        policy = self.get_access_policy(name)
        if "title" in payload:
            policy["title"] = as_str(payload, "title")
        policy["etag"] = self.deps.ids.next_id()[:8]
        self.deps.store.put(POLICIES, name, policy)
        return _operation(name, policy)

    def delete_access_policy(self, name: str) -> dict[str, Any]:
        self.get_access_policy(name)
        self.deps.store.delete(POLICIES, name)
        for collection in (LEVELS, PERIMETERS):
            for key, _ in list(self.deps.store.scan(collection, f"{name}/")):
                self.deps.store.delete(collection, key)
        return _operation(name, {})

    # --- access levels ------------------------------------------------------------------

    def create_access_level(self, parent: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.deps.parity.check_access_level_scope(bool(parent))
        self.get_access_policy(parent)
        self.deps.parity.check_custom_access_level(payload)
        name = self._child_name(parent, payload, "accessLevels")
        if self.deps.store.get(LEVELS, name) is not None:
            raise AlreadyExists(f"Access level {name!r} already exists.")
        level = {
            "name": name,
            "title": as_str(payload, "title"),
            "description": as_str(payload, "description"),
            "basic": self._basic(payload),
        }
        self.deps.store.put(LEVELS, name, level)
        return _operation(name, level)

    def get_access_level(self, name: str) -> dict[str, Any]:
        level = self.deps.store.get(LEVELS, name)
        if level is None:
            raise NotFound(f"Access level {name!r} not found.")
        return level

    def list_access_levels(self, parent: str) -> dict[str, Any]:
        return {
            "accessLevels": [
                level for _, level in self.deps.store.scan(LEVELS, f"{parent}/accessLevels/")
            ]
        }

    def patch_access_level(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        level = self.get_access_level(name)
        self.deps.parity.check_custom_access_level(payload)
        for field in ("title", "description"):
            if field in payload:
                level[field] = as_str(payload, field)
        if "basic" in payload:
            level["basic"] = self._basic(payload)
        self.deps.store.put(LEVELS, name, level)
        return _operation(name, level)

    def delete_access_level(self, name: str) -> dict[str, Any]:
        self.get_access_level(name)
        self.deps.store.delete(LEVELS, name)
        return _operation(name, {})

    # --- service perimeters -------------------------------------------------------------

    def create_service_perimeter(self, parent: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.get_access_policy(parent)
        perimeter_type = as_enum(
            payload, "perimeterType", PERIMETER_TYPE_BY_NUMBER, DEFAULT_PERIMETER_TYPE
        )
        self.deps.parity.check_perimeter_type(perimeter_type)
        name = self._child_name(parent, payload, "servicePerimeters")
        if self.deps.store.get(PERIMETERS, name) is not None:
            raise AlreadyExists(f"Service perimeter {name!r} already exists.")
        perimeter = {
            "name": name,
            "title": as_str(payload, "title"),
            "description": as_str(payload, "description"),
            "perimeterType": perimeter_type,
            "status": self._status(payload, "status"),
        }
        if payload.get("spec"):
            perimeter["spec"] = self._status(payload, "spec")
            perimeter["useExplicitDryRunSpec"] = bool(payload.get("useExplicitDryRunSpec"))
        self.deps.store.put(PERIMETERS, name, perimeter)
        return _operation(name, perimeter)

    def get_service_perimeter(self, name: str) -> dict[str, Any]:
        perimeter = self.deps.store.get(PERIMETERS, name)
        if perimeter is None:
            raise NotFound(f"Service perimeter {name!r} not found.")
        return perimeter

    def list_service_perimeters(self, parent: str) -> dict[str, Any]:
        return {
            "servicePerimeters": [
                perimeter
                for _, perimeter in self.deps.store.scan(PERIMETERS, f"{parent}/servicePerimeters/")
            ]
        }

    def patch_service_perimeter(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        perimeter = self.get_service_perimeter(name)
        if "perimeterType" in payload:
            requested = as_enum(payload, "perimeterType", PERIMETER_TYPE_BY_NUMBER)
            self.deps.parity.check_perimeter_type(requested)
            perimeter["perimeterType"] = requested
        for field in ("title", "description"):
            if field in payload:
                perimeter[field] = as_str(payload, field)
        for field in ("status", "spec"):
            if field in payload:
                perimeter[field] = self._status(payload, field)
        self.deps.store.put(PERIMETERS, name, perimeter)
        return _operation(name, perimeter)

    def delete_service_perimeter(self, name: str) -> dict[str, Any]:
        self.get_service_perimeter(name)
        self.deps.store.delete(PERIMETERS, name)
        return _operation(name, {})

    # --- helpers ------------------------------------------------------------------------

    def _child_name(self, parent: str, payload: dict[str, Any], collection: str) -> str:
        name = as_str(payload, "name")
        if not name:
            raise InvalidArgument(f"Field 'name' is required, e.g. '{parent}/{collection}/x'.")
        if not name.startswith(f"{parent}/{collection}/"):
            raise InvalidArgument(
                f"Name {name!r} does not belong to {parent!r}; it must start with "
                f"'{parent}/{collection}/'."
            )
        return name

    def _basic(self, payload: dict[str, Any]) -> dict[str, Any]:
        basic = as_dict(payload, "basic")
        return {
            "combiningFunction": as_str(basic, "combiningFunction", "AND"),
            "conditions": as_dict_list(basic, "conditions"),
        }

    def _status(self, payload: dict[str, Any], field: str) -> dict[str, Any]:
        """Validate the perimeter config against every S3NS narrowing, then normalise it."""
        config = as_dict(payload, field)
        services = as_list(config, "restrictedServices")
        self.deps.parity.check_perimeter_services(services)
        rules = [
            *as_dict_list(config, "ingressPolicies"),
            *as_dict_list(config, "egressPolicies"),
        ]
        for rule in rules:
            self.deps.parity.check_perimeter_rule(rule)
        return {
            "resources": as_list(config, "resources"),
            "accessLevels": as_list(config, "accessLevels"),
            "restrictedServices": services,
            "vpcAccessibleServices": as_dict(config, "vpcAccessibleServices"),
            "ingressPolicies": as_dict_list(config, "ingressPolicies"),
            "egressPolicies": as_dict_list(config, "egressPolicies"),
        }


def _operation(name: str, response: dict[str, Any]) -> dict[str, Any]:
    return done_operation(f"operations/{name}", response)
