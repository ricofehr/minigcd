"""Cloud Quotas v1: quota preferences.

On Cloud de Confiance a quota *increase* goes through a support ticket, which no API call can
express, so the emulator grants every preference as asked (``grantedValue`` equals
``preferredValue``) and only keeps its ``region`` and ``zone`` dimensions inside the S3NS
region. The API has no delete; Terraform simply forgets a preference on destroy.
"""

from __future__ import annotations

import re
from typing import Any

from ...domain.errors import InvalidArgument
from ...domain.names import validate_token_id
from ..payload import apply_update_mask, as_dict, as_str
from .base import Collection, ServiceDeps

_OUTPUT_ONLY = ("name", "etag", "createTime", "updateTime", "reconciling")
_CONFIG_OUTPUT_ONLY = ("grantedValue", "traceId", "requestOrigin")
_PARENT = re.compile(r"^(projects|folders|organizations)/[^/]+/locations/[^/]+$")


class CloudQuotasService:
    """Use cases for cloudquotas.s3nsapis.fr."""

    def __init__(self, deps: ServiceDeps):
        self.deps = deps
        self.preferences = Collection(deps.store, "cloudquotas_preferences", "Quota preference")

    def create_preference(
        self, parent: str, preference_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        if not _PARENT.match(parent):
            raise InvalidArgument(
                f"Parent {parent!r} must be a project, folder or organization location."
            )
        for field in ("service", "quotaId"):
            if not as_str(payload, field):
                raise InvalidArgument(f"Field {field!r} is required.")
        preference_id = preference_id or self.deps.ids.next_id()[:12]
        name = f"{parent}/quotaPreferences/{validate_token_id('quota preference', preference_id)}"
        now = self.deps.clock.now_rfc3339()
        preference = self._granted({**self._input(payload), "name": name, "createTime": now})
        return self.preferences.create(name, {**preference, "updateTime": now})

    def get_preference(self, name: str) -> dict[str, Any]:
        return self.preferences.get(name)

    def list_preferences(self, parent: str) -> dict[str, Any]:
        return {"quotaPreferences": self.preferences.list(f"{parent}/quotaPreferences/")}

    def patch_preference(
        self, name: str, payload: dict[str, Any], update_mask: str
    ) -> dict[str, Any]:
        patched = apply_update_mask(
            self.get_preference(name), self._input(payload), update_mask, _OUTPUT_ONLY
        )
        patched["updateTime"] = self.deps.clock.now_rfc3339()
        return self.preferences.put(name, self._granted(patched))

    def _input(self, payload: dict[str, Any]) -> dict[str, Any]:
        preference = {key: value for key, value in payload.items() if key not in _OUTPUT_ONLY}
        if "quotaConfig" in preference:
            config = as_dict(preference, "quotaConfig")
            preference["quotaConfig"] = {
                key: value for key, value in config.items() if key not in _CONFIG_OUTPUT_ONLY
            }
        return preference

    def _granted(self, preference: dict[str, Any]) -> dict[str, Any]:
        """Check the dimensions and grant the preferred value, as a ticket eventually would."""
        self.deps.parity.check_quota_dimensions(as_dict(preference, "dimensions"))
        config = as_dict(preference, "quotaConfig")
        if "preferredValue" not in config:
            raise InvalidArgument("Field 'quotaConfig.preferredValue' is required.")
        config.update(grantedValue=config["preferredValue"], traceId=self.deps.ids.next_id()[:16])
        return {
            **preference,
            "quotaConfig": config,
            "etag": self.deps.ids.next_id()[:12],
            "reconciling": False,
        }
