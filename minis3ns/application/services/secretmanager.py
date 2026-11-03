"""Secret Manager v1: global and regional secrets, and their versions.

Cloud de Confiance has no regional endpoints, so regional secrets
(``projects/p/locations/l/secrets/s``) are served by the same API as global ones. Global
secrets replicate automatically only; user-managed replication is refused.

This is the one API among the 2026-10 additions with a data plane worth emulating: a version
stores its payload, and ``:access`` returns it, because that is what applications call.
"""

from __future__ import annotations

from typing import Any

from ...domain.errors import FailedPrecondition, InvalidArgument, NotFound
from ...domain.names import validate_token_id
from ..payload import apply_update_mask, as_dict, as_str
from .base import Collection, IamPolicyMixin, ServiceDeps

LATEST = "latest"
ENABLED, DISABLED, DESTROYED = "ENABLED", "DISABLED", "DESTROYED"

_OUTPUT_ONLY = ("name", "createTime", "etag")
_INPUT_ONLY = ("ttl",)


class SecretManagerService(IamPolicyMixin):
    """Use cases for secretmanager.s3nsapis.fr."""

    def __init__(self, deps: ServiceDeps):
        self.deps = deps
        self.secrets = Collection(deps.store, "secretmanager_secrets", "Secret")
        self.versions = Collection(deps.store, "secretmanager_versions", "Secret version")
        self.payloads = Collection(deps.store, "secretmanager_payloads", "Secret payload")

    # --- secrets ------------------------------------------------------------------------

    def create_secret(self, parent: str, secret_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        validate_token_id("secret", secret_id)
        location = _location_of(parent)
        if location:
            self.deps.parity.check_regional_location(location)
        else:
            replication = as_dict(payload, "replication")
            if not replication:
                raise InvalidArgument("A global secret requires 'replication'.")
            self.deps.parity.check_secret_replication(replication)
        secret = {
            key: value
            for key, value in payload.items()
            if key not in _OUTPUT_ONLY and key not in _INPUT_ONLY
        }
        if "ttl" in payload:
            secret["expireTime"] = self._expiry(as_str(payload, "ttl"))
        name = f"{parent}/secrets/{secret_id}"
        secret.update(name=name, createTime=self.deps.clock.now_rfc3339(), etag=self._etag())
        return self.secrets.create(name, secret)

    def get_secret(self, name: str) -> dict[str, Any]:
        return self.secrets.get(name)

    def list_secrets(self, parent: str) -> dict[str, Any]:
        return {"secrets": self.secrets.list(f"{parent}/secrets/")}

    def patch_secret(self, name: str, payload: dict[str, Any], update_mask: str) -> dict[str, Any]:
        secret = self.get_secret(name)
        body = {key: value for key, value in payload.items() if key not in _OUTPUT_ONLY}
        if "replication" in body and not _location_of(name):
            self.deps.parity.check_secret_replication(as_dict(body, "replication"))
        patched = apply_update_mask(secret, body, update_mask, _OUTPUT_ONLY)
        if "ttl" in patched:
            patched["expireTime"] = self._expiry(str(patched.pop("ttl")))
        patched["etag"] = self._etag()
        return self.secrets.put(name, patched)

    def delete_secret(self, name: str) -> dict[str, Any]:
        self.secrets.delete(name)
        for version in self.versions.list(f"{name}/versions/"):
            self.versions.delete(version["name"])
            # A destroyed version has already lost its payload.
            self.deps.store.delete(self.payloads.collection, version["name"])
        return {}

    # --- versions -----------------------------------------------------------------------

    def add_version(self, secret_name: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.get_secret(secret_name)
        data = as_dict(payload, "payload")
        if "data" not in data:
            raise InvalidArgument("Field 'payload.data' is required.")
        number = len(self.versions.list(f"{secret_name}/versions/")) + 1
        name = f"{secret_name}/versions/{number}"
        version = {
            "name": name,
            "createTime": self.deps.clock.now_rfc3339(),
            "state": ENABLED,
            "etag": self._etag(),
            "clientSpecifiedPayloadChecksum": "dataCrc32c" in data,
        }
        if not _location_of(secret_name):
            version["replicationStatus"] = {"automatic": {}}
        self.payloads.put(name, {key: data[key] for key in ("data", "dataCrc32c") if key in data})
        return self.versions.create(name, version)

    def get_version(self, name: str) -> dict[str, Any]:
        return self.versions.get(self._resolve(name))

    def list_versions(self, secret_name: str) -> dict[str, Any]:
        self.get_secret(secret_name)
        versions = self.versions.list(f"{secret_name}/versions/")
        return {"versions": sorted(versions, key=_number, reverse=True)}

    def access_version(self, name: str) -> dict[str, Any]:
        version = self.get_version(name)
        if version["state"] != ENABLED:
            raise FailedPrecondition(
                f"Secret version {version['name']!r} is in {version['state']} state."
            )
        return {"name": version["name"], "payload": self.payloads.get(version["name"])}

    def set_version_state(self, name: str, state: str) -> dict[str, Any]:
        version = self.get_version(name)
        if version["state"] == DESTROYED:
            raise FailedPrecondition(f"Secret version {version['name']!r} is destroyed.")
        version.update(state=state, etag=self._etag())
        if state == DESTROYED:
            version["destroyTime"] = self.deps.clock.now_rfc3339()
            self.payloads.delete(version["name"])
        return self.versions.put(version["name"], version)

    # --- helpers ------------------------------------------------------------------------

    def _resolve(self, name: str) -> str:
        """``.../versions/latest`` is the most recently created version, whatever its state.

        A disabled latest version is therefore refused on access rather than skipped, as the
        real API does: disabling the newest version does not roll back to the previous one.
        """
        secret_name, _, version_id = name.rpartition("/versions/")
        if version_id != LATEST:
            return name
        versions = self.versions.list(f"{self.get_secret(secret_name)['name']}/versions/")
        if not versions:
            raise NotFound(f"Secret {secret_name!r} has no versions.")
        return max(versions, key=_number)["name"]

    def _expiry(self, ttl: str) -> str:
        try:
            seconds = int(float(ttl.rstrip("s")))
            return self.deps.clock.rfc3339_in(seconds)
        except (ValueError, OverflowError) as error:
            raise InvalidArgument(
                f"Invalid ttl {ttl!r}; expected a duration like '3600s'."
            ) from error

    def _etag(self) -> str:
        return f'"{self.deps.ids.next_id()[:12]}"'


def _location_of(name: str) -> str:
    """``projects/p/locations/l/...`` -> ``l``; empty for a global secret."""
    parts = name.split("/")
    return parts[3] if len(parts) > 3 and parts[2] == "locations" else ""


def _number(version: dict[str, Any]) -> int:
    return int(version["name"].rsplit("/", 1)[1])
