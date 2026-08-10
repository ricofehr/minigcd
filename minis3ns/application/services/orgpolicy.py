"""Organization Policy Service v2.

Policies attach to a project, folder or organization and are keyed by constraint name, so the
resource name is ``<parent>/policies/<constraint>``. ``getEffectivePolicy`` walks up that
chain, which is the only part of this API with logic rather than storage — and the part worth
emulating, because "why is my policy not taking effect" is a hierarchy question.

The built-in constraint list is deliberately short and S3NS-shaped: the constraints that
matter in Cloud de Confiance are the ones about locations and about resources that do not
exist here.
"""

from __future__ import annotations

from typing import Any

from ...domain.errors import AlreadyExists, InvalidArgument, NotFound
from ..payload import as_dict, as_str
from .base import ServiceDeps

POLICIES = "orgpolicy_policies"
CUSTOM_CONSTRAINTS = "orgpolicy_custom_constraints"

PARENT_COLLECTIONS = ("projects", "folders", "organizations")

BUILT_IN_CONSTRAINTS: tuple[dict[str, Any], ...] = (
    {
        "name": "constraints/gcp.resourceLocations",
        "displayName": "Google Cloud Platform - Resource Location Restriction",
        "description": "Defines the set of locations where resources can be created.",
        "constraintDefault": "ALLOW",
        "listConstraint": {"supportsIn": True, "supportsUnder": True},
    },
    {
        "name": "constraints/compute.vmExternalIpAccess",
        "displayName": "Define allowed external IPs for VM instances",
        "description": "Restricts which VM instances may use an external IP address.",
        "constraintDefault": "ALLOW",
        "listConstraint": {"supportsIn": False, "supportsUnder": False},
    },
    {
        "name": "constraints/compute.requireShieldedVm",
        "displayName": "Shielded VMs",
        "description": "Requires new VM instances to use Shielded VM.",
        "constraintDefault": "ALLOW",
        "booleanConstraint": {},
    },
    {
        "name": "constraints/iam.disableServiceAccountKeyCreation",
        "displayName": "Disable service account key creation",
        "description": "Prevents the creation of service account external keys.",
        "constraintDefault": "ALLOW",
        "booleanConstraint": {},
    },
    {
        "name": "constraints/storage.uniformBucketLevelAccess",
        "displayName": "Enforce uniform bucket-level access",
        "description": "Requires buckets to use uniform bucket-level access.",
        "constraintDefault": "ALLOW",
        "booleanConstraint": {},
    },
)


class OrgPolicyService:
    """Use cases for orgpolicy.s3nsapis.fr."""

    def __init__(self, deps: ServiceDeps):
        self.deps = deps

    # --- policies -----------------------------------------------------------------------

    def create_policy(self, parent: str, payload: dict[str, Any]) -> dict[str, Any]:
        _validate_parent(parent)
        name = as_str(payload, "name")
        if not name:
            raise InvalidArgument("Field 'name' is required, e.g. 'projects/p/policies/c'.")
        if not name.startswith(f"{parent}/policies/"):
            raise InvalidArgument(
                f"Policy name {name!r} does not belong to parent {parent!r}; it must start with "
                f"'{parent}/policies/'."
            )
        if self.deps.store.get(POLICIES, name) is not None:
            raise AlreadyExists(f"Policy {name!r} already exists.")
        policy = self._build_policy(name, payload)
        self.deps.store.put(POLICIES, name, policy)
        return policy

    def get_policy(self, name: str) -> dict[str, Any]:
        policy = self.deps.store.get(POLICIES, name)
        if policy is None:
            raise NotFound(f"Policy {name!r} not found.")
        return policy

    def list_policies(self, parent: str) -> dict[str, Any]:
        _validate_parent(parent)
        return {
            "policies": [
                policy for _, policy in self.deps.store.scan(POLICIES, f"{parent}/policies/")
            ]
        }

    def patch_policy(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.get_policy(name)
        policy = self._build_policy(name, payload)
        self.deps.store.put(POLICIES, name, policy)
        return policy

    def delete_policy(self, name: str) -> dict[str, Any]:
        self.get_policy(name)
        self.deps.store.delete(POLICIES, name)
        return {}

    def get_effective_policy(self, name: str) -> dict[str, Any]:
        """Resolve a policy against the resource hierarchy, nearest ancestor first.

        ``inheritFromParent: false`` or an explicit ``reset`` stops the walk — that is the
        whole point of the method, and getting it wrong is why an inherited policy appears to
        do nothing.
        """
        parent, _, constraint = name.rpartition("/policies/")
        rules: list[dict[str, Any]] = []
        for ancestor in self._ancestors(parent):
            policy = self.deps.store.get(POLICIES, f"{ancestor}/policies/{constraint}")
            if policy is None:
                continue
            spec = policy.get("spec", {})
            rules = list(spec.get("rules", [])) + rules
            if spec.get("reset") or not spec.get("inheritFromParent", False):
                break
        return {
            "name": name,
            "spec": {
                "rules": rules,
                "etag": self.deps.ids.next_id()[:8],
                "updateTime": self.deps.clock.now_rfc3339(),
            },
        }

    # --- constraints --------------------------------------------------------------------

    def list_constraints(self, parent: str) -> dict[str, Any]:
        _validate_parent(parent)
        custom = [
            constraint for _, constraint in self.deps.store.scan(CUSTOM_CONSTRAINTS, f"{parent}/")
        ]
        return {"constraints": [*BUILT_IN_CONSTRAINTS, *custom]}

    def create_custom_constraint(self, parent: str, payload: dict[str, Any]) -> dict[str, Any]:
        if not parent.startswith("organizations/"):
            raise InvalidArgument("Custom constraints can only be created on an organization.")
        name = as_str(payload, "name")
        if not name.startswith(f"{parent}/customConstraints/"):
            raise InvalidArgument(
                f"Custom constraint name {name!r} must start with "
                f"'{parent}/customConstraints/'."
            )
        constraint = {
            "name": name,
            "resourceTypes": payload.get("resourceTypes", []),
            "methodTypes": payload.get("methodTypes", []),
            "condition": as_str(payload, "condition"),
            "actionType": as_str(payload, "actionType", "ALLOW"),
            "displayName": as_str(payload, "displayName"),
            "description": as_str(payload, "description"),
            "updateTime": self.deps.clock.now_rfc3339(),
        }
        self.deps.store.put(CUSTOM_CONSTRAINTS, f"{parent}/{name}", constraint)
        return constraint

    def get_custom_constraint(self, name: str) -> dict[str, Any]:
        parent = name.split("/customConstraints/")[0]
        constraint = self.deps.store.get(CUSTOM_CONSTRAINTS, f"{parent}/{name}")
        if constraint is None:
            raise NotFound(f"Custom constraint {name!r} not found.")
        return constraint

    def list_custom_constraints(self, parent: str) -> dict[str, Any]:
        return {
            "customConstraints": [
                constraint
                for _, constraint in self.deps.store.scan(CUSTOM_CONSTRAINTS, f"{parent}/")
            ]
        }

    def delete_custom_constraint(self, name: str) -> dict[str, Any]:
        self.get_custom_constraint(name)
        parent = name.split("/customConstraints/")[0]
        self.deps.store.delete(CUSTOM_CONSTRAINTS, f"{parent}/{name}")
        return {}

    # --- helpers ------------------------------------------------------------------------

    def _build_policy(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        spec = as_dict(payload, "spec")
        policy: dict[str, Any] = {
            "name": name,
            "spec": {
                "etag": self.deps.ids.next_id()[:8],
                "updateTime": self.deps.clock.now_rfc3339(),
                "rules": spec.get("rules", []),
                "inheritFromParent": bool(spec.get("inheritFromParent")),
                "reset": bool(spec.get("reset")),
            },
        }
        if payload.get("dryRunSpec"):
            policy["dryRunSpec"] = payload["dryRunSpec"]
        return policy

    def _ancestors(self, parent: str) -> list[str]:
        """A project's ancestors, nearest first.

        The emulator does not model a folder tree, so a project resolves against itself and
        then the organization it names — enough to show inheritance working without inventing
        a hierarchy the caller never created.
        """
        chain = [parent]
        if parent.startswith("projects/"):
            project = self.deps.store.get("projects", parent.split("/", 1)[1])
            organization = (project or {}).get("parent", "")
            if organization.startswith(("organizations/", "folders/")):
                chain.append(organization)
        return chain


def _validate_parent(parent: str) -> None:
    collection = parent.split("/", 1)[0]
    if collection not in PARENT_COLLECTIONS:
        raise InvalidArgument(
            f"Invalid parent {parent!r}: expected one of "
            f"{', '.join(f'{name}/*' for name in PARENT_COLLECTIONS)}."
        )
