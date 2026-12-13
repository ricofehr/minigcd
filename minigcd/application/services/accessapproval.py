"""Access Approval v1 — the API behind Access Transparency.

Cloud de Confiance is a sovereign cloud, so this is the product customers actually exercise:
settings say which key must sign an approval and where notifications go, and approval requests
are the record of an operator asking to touch customer data.

Nothing generates approval requests here — that would need a real operator — so the emulator
exposes settings CRUD, request listing, and ``approve``/``dismiss``/``invalidate`` on requests
seeded through the emulator's own route. That is enough for the thing worth testing locally:
that Terraform can configure the settings and that a client can walk the request lifecycle.
"""

from __future__ import annotations

from typing import Any

from ...domain.errors import InvalidArgument, NotFound
from ..payload import as_bool, as_list, as_str
from .base import ServiceDeps

SETTINGS = "aa_settings"
REQUESTS = "aa_approval_requests"

PARENT_COLLECTIONS = ("projects", "folders", "organizations")


class AccessApprovalService:
    """Use cases for accessapproval.s3nsapis.fr."""

    def __init__(self, deps: ServiceDeps):
        self.deps = deps

    # --- settings -----------------------------------------------------------------------

    def get_settings(self, parent: str) -> dict[str, Any]:
        _validate_parent(parent)
        stored = self.deps.store.get(SETTINGS, parent)
        if stored is not None:
            return stored
        return {
            "name": f"{parent}/accessApprovalSettings",
            "enrolledServices": [],
            "enrolledAncestor": False,
            "activeKeyVersion": "",
            "ancestorHasActiveKeyVersion": False,
            "invalidKeyVersion": False,
            "notificationEmails": [],
        }

    def update_settings(self, parent: str, payload: dict[str, Any]) -> dict[str, Any]:
        _validate_parent(parent)
        settings = {
            "name": f"{parent}/accessApprovalSettings",
            "notificationEmails": as_list(payload, "notificationEmails"),
            "enrolledServices": as_list(payload, "enrolledServices"),
            "enrolledAncestor": as_bool(payload, "enrolledAncestor"),
            "activeKeyVersion": as_str(payload, "activeKeyVersion"),
            "ancestorHasActiveKeyVersion": False,
            "invalidKeyVersion": False,
            "preferNoBroadApprovalRequests": as_bool(payload, "preferNoBroadApprovalRequests"),
            "notificationPubsubTopic": as_str(payload, "notificationPubsubTopic"),
        }
        self.deps.store.put(SETTINGS, parent, settings)
        return settings

    def delete_settings(self, parent: str) -> dict[str, Any]:
        _validate_parent(parent)
        self.deps.store.delete(SETTINGS, parent)
        return {}

    # --- approval requests --------------------------------------------------------------

    def create_request(self, parent: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Not a real API method — real requests come from an operator asking for access.

        Exposed so the approve/dismiss lifecycle is reachable in a local test.
        """
        _validate_parent(parent)
        request_id = self.deps.ids.next_id()[:16]
        name = f"{parent}/approvalRequests/{request_id}"
        request = {
            "name": name,
            "requestedResourceName": as_str(payload, "requestedResourceName", parent),
            "requestedReason": {
                "type": as_str(payload, "requestedReasonType", "CUSTOMER_INITIATED_SUPPORT"),
                "detail": as_str(payload, "requestedReasonDetail"),
            },
            "requestedLocations": {
                "principalOfficeCountry": "FR",
                "principalPhysicalLocationCountry": "FR",
            },
            "requestTime": self.deps.clock.now_rfc3339(),
            "requestedExpiration": self.deps.clock.rfc3339_in(7 * 24 * 3600),
        }
        self.deps.store.put(REQUESTS, name, request)
        return request

    def get_request(self, name: str) -> dict[str, Any]:
        request = self.deps.store.get(REQUESTS, name)
        if request is None:
            raise NotFound(f"Approval request {name!r} not found.")
        return request

    def list_requests(self, parent: str, state_filter: str = "") -> dict[str, Any]:
        _validate_parent(parent)
        requests = [
            request
            for _, request in self.deps.store.scan(REQUESTS, f"{parent}/approvalRequests/")
            if _matches_state(request, state_filter)
        ]
        return {"approvalRequests": requests}

    def approve_request(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        request = self.get_request(name)
        if "dismiss" in request:
            raise InvalidArgument(
                f"Approval request {name!r} was dismissed and cannot be approved."
            )
        request["approve"] = {
            "approveTime": self.deps.clock.now_rfc3339(),
            "expireTime": as_str(payload, "expireTime")
            or self.deps.clock.rfc3339_in(7 * 24 * 3600),
            "signatureInfo": {"googlePublicKeyPem": "", "customerKmsKeyVersion": ""},
            "autoApproved": False,
        }
        self.deps.store.put(REQUESTS, name, request)
        return request

    def dismiss_request(self, name: str) -> dict[str, Any]:
        request = self.get_request(name)
        if "approve" in request:
            raise InvalidArgument(
                f"Approval request {name!r} was approved and cannot be dismissed."
            )
        request["dismiss"] = {"dismissTime": self.deps.clock.now_rfc3339()}
        self.deps.store.put(REQUESTS, name, request)
        return request

    def invalidate_request(self, name: str) -> dict[str, Any]:
        request = self.get_request(name)
        if "approve" not in request:
            raise InvalidArgument(
                f"Approval request {name!r} is not approved, so it cannot be invalidated."
            )
        request["approve"]["invalidateTime"] = self.deps.clock.now_rfc3339()
        self.deps.store.put(REQUESTS, name, request)
        return request


def _matches_state(request: dict[str, Any], state_filter: str) -> bool:
    state = state_filter.strip().upper()
    if not state or state == "ALL":
        return True
    if state == "APPROVED":
        return "approve" in request
    if state == "DISMISSED":
        return "dismiss" in request
    if state == "PENDING":
        return "approve" not in request and "dismiss" not in request
    return True


def _validate_parent(parent: str) -> None:
    collection = parent.split("/", 1)[0]
    if collection not in PARENT_COLLECTIONS:
        raise InvalidArgument(
            f"Invalid parent {parent!r}: expected one of "
            f"{', '.join(f'{name}/*' for name in PARENT_COLLECTIONS)}."
        )
