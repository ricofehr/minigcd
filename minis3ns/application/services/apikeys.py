"""API Keys v2."""

from __future__ import annotations

from typing import Any

from ...domain.errors import NotFound
from .base import ServiceDeps

API_KEYS = "api_keys"


class ApiKeysService:
    def __init__(self, deps: ServiceDeps):
        self.deps = deps

    def create(self, project_id: str, location: str, payload: dict[str, Any]) -> dict[str, Any]:
        key_id = payload.get("keyId") or self.deps.ids.next_id()[:12]
        name = f"projects/{project_id}/locations/{location}/keys/{key_id}"
        now = self.deps.clock.now_rfc3339()
        key = {
            "name": name,
            "uid": self.deps.ids.next_id(),
            "displayName": payload.get("displayName", key_id),
            "keyString": f"MINIS3NS-{self.deps.ids.next_id()[:32]}",
            "restrictions": payload.get("restrictions", {}),
            "createTime": now,
            "updateTime": now,
            "etag": self.deps.ids.next_id()[:8],
        }
        self.deps.store.put(API_KEYS, name, key)
        return key

    def get(self, name: str) -> dict[str, Any]:
        key = self.deps.store.get(API_KEYS, name)
        if key is None:
            raise NotFound(f"API key {name!r} not found.")
        return key

    def get_key_string(self, name: str) -> dict[str, Any]:
        return {"keyString": self.get(name)["keyString"]}

    def list(self, parent: str) -> list[dict[str, Any]]:
        return [key for _, key in self.deps.store.scan(API_KEYS, f"{parent}/keys/")]

    def update(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        key = self.get(name)
        for field in ("displayName", "restrictions"):
            if field in payload:
                key[field] = payload[field]
        key["updateTime"] = self.deps.clock.now_rfc3339()
        self.deps.store.put(API_KEYS, name, key)
        return key

    def delete(self, name: str) -> dict[str, Any]:
        key = self.get(name)
        self.deps.store.delete(API_KEYS, name)
        key["deleteTime"] = self.deps.clock.now_rfc3339()
        return key
