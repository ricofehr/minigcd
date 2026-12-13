"""Cloud Storage payload adapters: memory for ephemeral runs, filesystem when persisting."""

from __future__ import annotations

import hashlib
import threading
from pathlib import Path

from ..domain.errors import NotFound


class InMemoryObjectStore:
    def __init__(self) -> None:
        self._blobs: dict[str, bytes] = {}
        self._lock = threading.RLock()

    def write(self, key: str, data: bytes) -> None:
        with self._lock:
            self._blobs[key] = data

    def read(self, key: str) -> bytes:
        with self._lock:
            if key not in self._blobs:
                raise NotFound(f"No such object: {key}")
            return self._blobs[key]

    def remove(self, key: str) -> None:
        with self._lock:
            self._blobs.pop(key, None)

    def exists(self, key: str) -> bool:
        with self._lock:
            return key in self._blobs


class FilesystemObjectStore:
    """Content-addressed on disk so that object names never collide with path separators."""

    def __init__(self, root: Path):
        self._root = root
        self._root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
        return self._root / digest[:2] / digest

    def write(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def read(self, key: str) -> bytes:
        path = self._path(key)
        if not path.exists():
            raise NotFound(f"No such object: {key}")
        return path.read_bytes()

    def remove(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def exists(self, key: str) -> bool:
        return self._path(key).exists()
