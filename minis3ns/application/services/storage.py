"""Cloud Storage JSON API v1.

The single-region parity rule bites here: Google Cloud accepts ``US``/``EU`` multi-region
bucket locations, Cloud de Confiance does not, and that is exactly the kind of failure this
emulator exists to surface locally.
"""

from __future__ import annotations

import hashlib
from base64 import b64encode
from typing import Any

from ...domain.errors import AlreadyExists, FailedPrecondition, InvalidArgument, NotFound
from ...domain.names import validate_bucket_name
from ..ports import ObjectStore
from .base import IamPolicyMixin, ServiceDeps

BUCKETS = "buckets"
OBJECTS = "objects"
UPLOADS = "resumable_uploads"

DEFAULT_STORAGE_CLASS = "STANDARD"
CRC32C_POLYNOMIAL = 0x82F63B78


class StorageService(IamPolicyMixin):
    def __init__(self, deps: ServiceDeps, objects: ObjectStore):
        self.deps = deps
        self.objects = objects

    # --- buckets ------------------------------------------------------------------------
    def create_bucket(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        name = payload.get("name")
        if not name:
            raise InvalidArgument("Field 'name' is required.")
        validate_bucket_name(name)

        location = payload.get("location", self.deps.universe.region)
        self.deps.parity.check_location(location)

        if self.deps.store.get(BUCKETS, name) is not None:
            raise AlreadyExists(f"Bucket {name!r} already exists.")

        now = self.deps.clock.now_rfc3339()
        bucket = {
            "kind": "storage#bucket",
            "id": name,
            "name": name,
            "projectNumber": "0",
            "project": project_id,
            "location": location.upper(),
            "locationType": "region",
            "storageClass": payload.get("storageClass", DEFAULT_STORAGE_CLASS),
            "timeCreated": now,
            "updated": now,
            "metageneration": "1",
            "labels": payload.get("labels", {}),
            "versioning": payload.get("versioning", {"enabled": False}),
            "iamConfiguration": payload.get(
                "iamConfiguration",
                {
                    "uniformBucketLevelAccess": {"enabled": False},
                    "publicAccessPrevention": "enforced",
                },
            ),
            "etag": self.deps.ids.next_id()[:8],
            "selfLink": self._bucket_link(name),
        }
        self.deps.store.put(BUCKETS, name, bucket)
        return bucket

    def get_bucket(self, name: str) -> dict[str, Any]:
        bucket = self.deps.store.get(BUCKETS, name)
        if bucket is None:
            raise NotFound(f"The specified bucket does not exist: {name}")
        return bucket

    def list_buckets(self, project_id: str, prefix: str = "") -> list[dict[str, Any]]:
        return [
            bucket
            for _, bucket in self.deps.store.scan(BUCKETS, prefix)
            if bucket.get("project") == project_id
        ]

    def update_bucket(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        bucket = self.get_bucket(name)
        if "location" in payload:
            self.deps.parity.check_location(payload["location"])
        for field in ("labels", "versioning", "storageClass", "iamConfiguration", "lifecycle"):
            if field in payload:
                bucket[field] = payload[field]
        bucket["updated"] = self.deps.clock.now_rfc3339()
        bucket["metageneration"] = str(int(bucket["metageneration"]) + 1)
        self.deps.store.put(BUCKETS, name, bucket)
        return bucket

    def delete_bucket(self, name: str) -> None:
        self.get_bucket(name)
        if any(True for _ in self.deps.store.scan(OBJECTS, f"{name}/")):
            raise FailedPrecondition(f"The bucket you tried to delete is not empty: {name}")
        self.deps.store.delete(BUCKETS, name)

    # --- objects ------------------------------------------------------------------------
    def upload_object(
        self, bucket_name: str, object_name: str, data: bytes, metadata: dict[str, Any]
    ) -> dict[str, Any]:
        self.get_bucket(bucket_name)
        if not object_name:
            raise InvalidArgument("Object name is required.")

        key = self._object_key(bucket_name, object_name)
        self.objects.write(key, data)

        existing = self.deps.store.get(OBJECTS, key)
        generation = str(int(existing["generation"]) + 1) if existing else "1"
        now = self.deps.clock.now_rfc3339()
        record = {
            "kind": "storage#object",
            "id": f"{bucket_name}/{object_name}/{generation}",
            "name": object_name,
            "bucket": bucket_name,
            "generation": generation,
            "metageneration": "1",
            "contentType": metadata.get("contentType", "application/octet-stream"),
            "size": str(len(data)),
            "md5Hash": b64encode(hashlib.md5(data).digest()).decode("ascii"),  # noqa: S324
            "crc32c": _crc32c_base64(data),
            "timeCreated": existing["timeCreated"] if existing else now,
            "updated": now,
            "storageClass": metadata.get("storageClass", DEFAULT_STORAGE_CLASS),
            "metadata": metadata.get("metadata", {}),
            "etag": self.deps.ids.next_id()[:8],
            "selfLink": f"{self._bucket_link(bucket_name)}/o/{object_name}",
            "mediaLink": (f"{self._download_link(bucket_name)}/o/{object_name}?alt=media"),
        }
        if "cacheControl" in metadata:
            record["cacheControl"] = metadata["cacheControl"]
        self.deps.store.put(OBJECTS, key, record)
        return record

    def get_object(self, bucket_name: str, object_name: str) -> dict[str, Any]:
        record = self.deps.store.get(OBJECTS, self._object_key(bucket_name, object_name))
        if record is None:
            raise NotFound(f"No such object: {bucket_name}/{object_name}")
        return record

    def download_object(self, bucket_name: str, object_name: str) -> tuple[bytes, str]:
        record = self.get_object(bucket_name, object_name)
        data = self.objects.read(self._object_key(bucket_name, object_name))
        return data, record["contentType"]

    def list_objects(
        self,
        bucket_name: str,
        prefix: str = "",
        delimiter: str = "",
    ) -> tuple[list[dict[str, Any]], list[str]]:
        """Returns ``(items, prefixes)``; ``delimiter`` produces the directory illusion."""
        self.get_bucket(bucket_name)
        key_prefix = self._object_key(bucket_name, prefix)
        records = [record for _, record in self.deps.store.scan(OBJECTS, key_prefix)]
        if not delimiter:
            return records, []

        items: list[dict[str, Any]] = []
        common: set[str] = set()
        for record in records:
            remainder = record["name"][len(prefix) :]
            head, separator, _ = remainder.partition(delimiter)
            if separator:
                common.add(f"{prefix}{head}{delimiter}")
            else:
                items.append(record)
        return items, sorted(common)

    def delete_object(self, bucket_name: str, object_name: str) -> None:
        key = self._object_key(bucket_name, object_name)
        if self.deps.store.get(OBJECTS, key) is None:
            raise NotFound(f"No such object: {bucket_name}/{object_name}")
        self.deps.store.delete(OBJECTS, key)
        self.objects.remove(key)

    def copy_object(
        self,
        source_bucket: str,
        source_object: str,
        target_bucket: str,
        target_object: str,
    ) -> dict[str, Any]:
        data, content_type = self.download_object(source_bucket, source_object)
        source = self.get_object(source_bucket, source_object)
        return self.upload_object(
            target_bucket,
            target_object,
            data,
            {"contentType": content_type, "metadata": source.get("metadata", {})},
        )

    def update_object_metadata(
        self, bucket_name: str, object_name: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        record = self.get_object(bucket_name, object_name)
        for field in ("contentType", "metadata", "cacheControl", "contentDisposition"):
            if field in payload:
                record[field] = payload[field]
        record["updated"] = self.deps.clock.now_rfc3339()
        record["metageneration"] = str(int(record["metageneration"]) + 1)
        self.deps.store.put(OBJECTS, self._object_key(bucket_name, object_name), record)
        return record

    # --- resumable uploads --------------------------------------------------------------
    def start_resumable_upload(
        self, bucket_name: str, object_name: str, metadata: dict[str, Any]
    ) -> str:
        self.get_bucket(bucket_name)
        upload_id = self.deps.ids.next_id("upload-")
        self.deps.store.put(
            UPLOADS,
            upload_id,
            {"bucket": bucket_name, "object": object_name, "metadata": metadata, "received": 0},
        )
        return upload_id

    def append_resumable_chunk(
        self, upload_id: str, data: bytes, is_final: bool
    ) -> tuple[dict[str, Any] | None, int]:
        """Append one chunk; commit the object once the last one arrives.

        Returns ``(object, received)`` where ``object`` is ``None`` while the upload is still
        incomplete — the caller answers ``308`` in that case, which is what a chunked client
        waits for before sending the next chunk.
        """
        session = self.deps.store.get(UPLOADS, upload_id)
        if session is None:
            raise NotFound(f"No such upload session: {upload_id}")

        buffer_key = self._upload_key(upload_id)
        buffered = self.objects.read(buffer_key) if session["received"] else b""
        buffered += data
        session["received"] = len(buffered)

        if not is_final:
            self.objects.write(buffer_key, buffered)
            self.deps.store.put(UPLOADS, upload_id, session)
            return None, session["received"]

        self.objects.remove(buffer_key)
        self.deps.store.delete(UPLOADS, upload_id)
        uploaded = self.upload_object(
            session["bucket"], session["object"], buffered, session.get("metadata", {})
        )
        return uploaded, len(buffered)

    def get_resumable_progress(self, upload_id: str) -> int:
        session = self.deps.store.get(UPLOADS, upload_id)
        if session is None:
            raise NotFound(f"No such upload session: {upload_id}")
        return int(session["received"])

    # --- helpers ------------------------------------------------------------------------
    def _object_key(self, bucket_name: str, object_name: str) -> str:
        return f"{bucket_name}/{object_name}"

    def _upload_key(self, upload_id: str) -> str:
        """Where a partially-received resumable upload is buffered."""
        return f"__minis3ns_uploads__/{upload_id}"

    def _bucket_link(self, name: str) -> str:
        return self.deps.link_for("storage", f"/storage/v1/b/{name}")

    def _download_link(self, name: str) -> str:
        return self.deps.link_for("storage", f"/download/storage/v1/b/{name}")


def _build_crc32c_table() -> list[int]:
    table = []
    for index in range(256):
        crc = index
        for _ in range(8):
            crc = (crc >> 1) ^ (CRC32C_POLYNOMIAL & -(crc & 1))
        table.append(crc)
    return table


_CRC32C_TABLE = _build_crc32c_table()


def _crc32c_base64(data: bytes) -> str:
    """CRC32C as the API reports it.

    Clients verify checksums with CRC32C, not CRC32, so the value has to be the real thing —
    a wrong-but-well-formed hash fails uploads in a confusing way. Table-driven rather than
    per-bit: this runs inline on the upload path, and a bit-at-a-time loop blocked the event
    loop for tens of seconds on a large object.
    """
    crc = 0xFFFFFFFF
    for byte in data:
        crc = _CRC32C_TABLE[(crc ^ byte) & 0xFF] ^ (crc >> 8)
    crc ^= 0xFFFFFFFF
    return b64encode(crc.to_bytes(4, "big")).decode("ascii")
