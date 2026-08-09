"""Shared collaborators and the IAM policy behaviour every resource-owning service reuses."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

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
