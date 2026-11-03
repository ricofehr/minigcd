"""State storage: in-memory by default, with an opt-in JSON snapshot on disk.

``MINIS3NS_PERSIST=1`` makes state survive a restart, mirroring ministack's ``PERSIST_STATE``.

Snapshots are coalesced rather than written per mutation. Writing the whole state on every
``put`` makes a batch endpoint quadratic — a single ``entries.write`` with a few thousand log
entries took tens of seconds and rewrote megabytes per entry.
"""

from __future__ import annotations

import atexit
import copy
import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Iterator

SNAPSHOT_VERSION = 1
SNAPSHOT_MIN_INTERVAL_SECONDS = 0.5


class InMemoryStore:
    """Flat collections keyed by resource name. Thread-safe; values are copied in and out."""

    def __init__(self, snapshot_path: Path | None = None):
        self._collections: dict[str, dict[str, dict[str, Any]]] = {}
        self._lock = threading.RLock()
        self._snapshot_path = snapshot_path
        self._last_saved_at = 0.0
        self._dirty = False
        if snapshot_path is not None:
            self._load()
            atexit.register(self.flush)

    def put(self, collection: str, key: str, value: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._collections.setdefault(collection, {})[key] = copy.deepcopy(value)
            self._save()
        return value

    def get(self, collection: str, key: str) -> dict[str, Any] | None:
        with self._lock:
            found = self._collections.get(collection, {}).get(key)
            return copy.deepcopy(found) if found is not None else None

    def delete(self, collection: str, key: str) -> bool:
        with self._lock:
            removed = self._collections.get(collection, {}).pop(key, None) is not None
            if removed:
                self._save()
            return removed

    def scan(self, collection: str, prefix: str = "") -> Iterator[tuple[str, dict[str, Any]]]:
        with self._lock:
            items = [
                (key, copy.deepcopy(value))
                for key, value in self._collections.get(collection, {}).items()
                if key.startswith(prefix)
            ]
        yield from sorted(items, key=lambda item: item[0])

    def clear(self) -> None:
        with self._lock:
            self._collections.clear()
            self._save()

    def flush(self) -> None:
        """Write the snapshot now, whatever the coalescing interval says."""
        with self._lock:
            self._write_snapshot()

    def _save(self) -> None:
        """Mark state dirty, writing at most once per interval."""
        if self._snapshot_path is None:
            return
        self._dirty = True
        if time.monotonic() - self._last_saved_at >= SNAPSHOT_MIN_INTERVAL_SECONDS:
            self._write_snapshot()

    def _write_snapshot(self) -> None:
        if self._snapshot_path is None or not self._dirty:
            return
        payload = {"version": SNAPSHOT_VERSION, "collections": self._collections}
        self._snapshot_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._snapshot_path.with_suffix(".tmp")
        # Owner-only from the first byte: the snapshot holds Secret Manager payloads and KMS
        # key material. fchmod also tightens a leftover temporary from an older version.
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(payload))
        temporary.replace(self._snapshot_path)
        self._last_saved_at = time.monotonic()
        self._dirty = False

    def _load(self) -> None:
        if self._snapshot_path is None or not self._snapshot_path.exists():
            return
        payload = json.loads(self._snapshot_path.read_text(encoding="utf-8"))
        if payload.get("version") != SNAPSHOT_VERSION:
            return
        self._collections = payload.get("collections", {})
