"""Shared collaborators and the IAM policy behaviour every resource-owning service reuses."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ...domain.errors import AlreadyExists, NotFound
from ...domain.iam import IamPolicy
from ...domain.universe import S3NS, Universe
from ..parity import ParityRules
from ..ports import Clock, IdGenerator, StateStore

POLICY_COLLECTION = "iam_policies"


@dataclass(frozen=True)
class ServiceDeps:
    """Collaborators injected into every use-case class (DIP)."""

    store: StateStore
    clock: Clock
    ids: IdGenerator
    parity: ParityRules
    universe: Universe = S3NS
    link_base: str | None = None
    """Base URL to put in ``selfLink``/``mediaLink``.

    Clients follow those links literally — ``google-cloud-storage`` downloads via
    ``mediaLink`` — so in endpoint-override mode they must point back at the emulator
    rather than at the real ``https://storage.s3nsapis.fr``. ``None`` means transparent
    mode, where the production URL is the emulator.
    """

    def link_for(self, host_prefix: str, path: str) -> str:
        """Absolute URL for a resource, honouring the active attachment mode."""
        root = self.link_base or f"https://{self.universe.endpoint(host_prefix)}"
        return f"{root}{path}"


class IamPolicyMixin:
    """``getIamPolicy`` / ``setIamPolicy`` / ``testIamPermissions`` for any resource name."""

    deps: ServiceDeps

    def get_iam_policy(self, resource: str) -> dict[str, Any]:
        stored = self.deps.store.get(POLICY_COLLECTION, resource)
        return stored if stored is not None else IamPolicy().to_api()

    def set_iam_policy(self, resource: str, payload: dict[str, Any]) -> dict[str, Any]:
        policy = IamPolicy.from_api(payload.get("policy", payload))
        policy.etag = self.deps.ids.next_id()[:8]
        stored = policy.to_api()
        self.deps.store.put(POLICY_COLLECTION, resource, stored)
        return stored

    def test_iam_permissions(self, resource: str, permissions: list[str]) -> dict[str, Any]:
        """Without real authentication every caller is an owner, so all permissions hold.

        Terraform and the client libraries call this on nearly every read; answering
        anything else would break plans for no benefit in a local emulator.
        """
        del resource
        return {"permissions": list(permissions)}


class Collection:
    """One resource type in the state store, keyed by its full resource name.

    Every resource-owning use case needs the same four moves — create unless it exists, get
    or 404, list under a parent, delete — and each error has to name the resource kind.
    """

    def __init__(self, store: StateStore, collection: str, kind: str):
        self.store = store
        self.collection = collection
        self.kind = kind

    def create(self, name: str, resource: dict[str, Any]) -> dict[str, Any]:
        if self.store.get(self.collection, name) is not None:
            raise AlreadyExists(f"{self.kind} {name!r} already exists.")
        return self.store.put(self.collection, name, resource)

    def get(self, name: str) -> dict[str, Any]:
        resource = self.store.get(self.collection, name)
        if resource is None:
            raise NotFound(f"{self.kind} {name!r} not found.")
        return resource

    def put(self, name: str, resource: dict[str, Any]) -> dict[str, Any]:
        return self.store.put(self.collection, name, resource)

    def delete(self, name: str) -> dict[str, Any]:
        resource = self.get(name)
        self.store.delete(self.collection, name)
        return resource

    def list(self, prefix: str) -> list[dict[str, Any]]:
        """Resources whose name starts with ``prefix``, e.g. ``projects/p/secrets/``."""
        return [resource for _, resource in self.store.scan(self.collection, prefix)]
