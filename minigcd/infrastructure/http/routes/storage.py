"""Cloud Storage JSON API v1 routes, including media and resumable uploads."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from starlette.requests import Request
from starlette.responses import Response

from ....domain.errors import InvalidArgument
from ..envelope import json_response
from ..router import Router, read_json

if TYPE_CHECKING:
    from ....context import Context


def build(context: "Context") -> list[Router]:
    router = Router("storage")
    service = context.storage

    # --- uploads (registered first: their paths are the most specific) -------------------
    @router.post("/upload/storage/v1/b/{bucket}/o")
    async def upload(request: Request, params: dict[str, str]) -> Response:
        bucket = params["bucket"]
        upload_type = request.query_params.get("uploadType", "media")
        body = await request.body()

        if upload_type == "resumable":
            metadata = json.loads(body) if body else {}
            name = metadata.get("name") or request.query_params.get("name", "")
            upload_id = service.start_resumable_upload(bucket, name, metadata)
            location = str(request.url.replace(query=f"uploadType=resumable&upload_id={upload_id}"))
            return Response(
                status_code=200, headers={"Location": location, "X-Upload-Id": upload_id}
            )

        if upload_type == "multipart":
            metadata, content = _parse_multipart_related(
                body, request.headers.get("content-type", "")
            )
            name = metadata.get("name") or request.query_params.get("name", "")
            return json_response(service.upload_object(bucket, name, content, metadata))

        name = request.query_params.get("name", "")
        metadata = {"contentType": request.headers.get("content-type", "application/octet-stream")}
        return json_response(service.upload_object(bucket, name, body, metadata))

    @router.put("/upload/storage/v1/b/{bucket}/o")
    async def continue_resumable(request: Request, params: dict[str, str]) -> Response:
        del params
        upload_id = request.query_params.get("upload_id", "")
        if not upload_id:
            raise InvalidArgument("Query parameter 'upload_id' is required.")

        body = await request.body()
        content_range = _parse_content_range(request.headers.get("content-range"))

        if content_range is not None and content_range.is_status_query:
            received = service.get_resumable_progress(upload_id)
            return _incomplete_response(received)

        is_final = content_range is None or content_range.is_final
        uploaded, received = service.append_resumable_chunk(upload_id, body, is_final)
        if uploaded is None:
            return _incomplete_response(received)
        return json_response(uploaded)

    # --- objects ------------------------------------------------------------------------
    @router.post(
        "/storage/v1/b/{bucket}/o/{object=**}/copyTo/b/{target_bucket}/o/{target_object=**}"
    )
    async def copy_object(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.copy_object(
                params["bucket"],
                params["object"],
                params["target_bucket"],
                params["target_object"],
            )
        )

    @router.get("/storage/v1/b/{bucket}/o")
    async def list_objects(request: Request, params: dict[str, str]) -> Response:
        items, prefixes = service.list_objects(
            params["bucket"],
            request.query_params.get("prefix", ""),
            request.query_params.get("delimiter", ""),
        )
        payload: dict[str, Any] = {"kind": "storage#objects", "items": items}
        if prefixes:
            payload["prefixes"] = prefixes
        return json_response(payload)

    @router.get("/storage/v1/b/{bucket}/o/{object=**}")
    async def get_object(request: Request, params: dict[str, str]) -> Response:
        bucket, name = params["bucket"], params["object"]
        if request.query_params.get("alt") == "media":
            data, content_type = service.download_object(bucket, name)
            return Response(data, media_type=content_type)
        return json_response(service.get_object(bucket, name))

    @router.get("/download/storage/v1/b/{bucket}/o/{object=**}")
    async def download_object(request: Request, params: dict[str, str]) -> Response:
        del request
        data, content_type = service.download_object(params["bucket"], params["object"])
        return Response(data, media_type=content_type)

    @router.patch("/storage/v1/b/{bucket}/o/{object=**}")
    async def patch_object(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.update_object_metadata(params["bucket"], params["object"], body)
        )

    @router.delete("/storage/v1/b/{bucket}/o/{object=**}")
    async def delete_object(request: Request, params: dict[str, str]) -> Response:
        del request
        service.delete_object(params["bucket"], params["object"])
        return Response(status_code=204)

    # --- buckets ------------------------------------------------------------------------
    @router.get("/storage/v1/b/{bucket}/iam")
    async def get_bucket_iam(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_iam_policy(f"buckets/{params['bucket']}"))

    @router.put("/storage/v1/b/{bucket}/iam")
    async def set_bucket_iam(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.set_iam_policy(f"buckets/{params['bucket']}", body))

    @router.get("/storage/v1/b/{bucket}/iam/testPermissions")
    async def test_bucket_iam(request: Request, params: dict[str, str]) -> Response:
        permissions = request.query_params.getlist("permissions")
        return json_response(
            service.test_iam_permissions(f"buckets/{params['bucket']}", permissions)
        )

    @router.post("/storage/v1/b")
    async def create_bucket(request: Request, params: dict[str, str]) -> Response:
        del params
        project_id = request.query_params.get("project", "")
        context.ensure_project(project_id)
        return json_response(service.create_bucket(project_id, await read_json(request)))

    @router.get("/storage/v1/b")
    async def list_buckets(request: Request, params: dict[str, str]) -> Response:
        del params
        buckets = service.list_buckets(
            request.query_params.get("project", ""), request.query_params.get("prefix", "")
        )
        return json_response({"kind": "storage#buckets", "items": buckets})

    @router.get("/storage/v1/b/{bucket}")
    async def get_bucket(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_bucket(params["bucket"]))

    @router.patch("/storage/v1/b/{bucket}")
    async def patch_bucket(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.update_bucket(params["bucket"], body))

    @router.put("/storage/v1/b/{bucket}")
    async def put_bucket(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.update_bucket(params["bucket"], body))

    @router.delete("/storage/v1/b/{bucket}")
    async def delete_bucket(request: Request, params: dict[str, str]) -> Response:
        del request
        service.delete_bucket(params["bucket"])
        return Response(status_code=204)

    return [router]


RESUME_INCOMPLETE = 308


@dataclass(frozen=True)
class ContentRange:
    """A parsed ``Content-Range`` from a chunked resumable upload."""

    first: int | None
    last: int | None
    total: int | None

    @property
    def is_status_query(self) -> bool:
        """``bytes */LENGTH`` — the client is asking how much arrived."""
        return self.first is None

    @property
    def is_final(self) -> bool:
        return self.total is not None and self.last is not None and self.last + 1 >= self.total


def _parse_content_range(header: str | None) -> ContentRange | None:
    """Parse ``bytes 0-255/512``, ``bytes 0-255/*`` or ``bytes */512``.

    Returns ``None`` when the header is absent, which means a single-shot upload.
    """
    if not header:
        return None
    match = re.match(r"bytes\s+(?:(\d+)-(\d+)|\*)/(?:(\d+)|\*)", header.strip())
    if not match:
        raise InvalidArgument(f"Malformed Content-Range header: {header!r}")
    first, last, total = match.groups()
    return ContentRange(
        first=int(first) if first is not None else None,
        last=int(last) if last is not None else None,
        total=int(total) if total is not None else None,
    )


def _incomplete_response(received: int) -> Response:
    """The ``308 Resume Incomplete`` a chunked client waits for between chunks."""
    headers = {"Range": f"bytes=0-{received - 1}"} if received else {}
    return Response(status_code=RESUME_INCOMPLETE, headers=headers)


def _parse_multipart_related(body: bytes, content_type: str) -> tuple[dict[str, Any], bytes]:
    """Split a ``multipart/related`` upload into its metadata and content parts.

    This is the shape ``google-cloud-storage`` sends for every small blob, so it has to be
    handled precisely rather than approximated.
    """
    boundary = ""
    for parameter in content_type.split(";"):
        key, separator, value = parameter.strip().partition("=")
        if separator and key.lower() == "boundary":
            boundary = value.strip('"')
    if not boundary:
        raise InvalidArgument("Multipart upload is missing a boundary parameter.")

    delimiter = f"--{boundary}".encode()
    sections = [part for part in body.split(delimiter) if part.strip() not in (b"", b"--")]
    if len(sections) < 2:
        raise InvalidArgument("Multipart upload must carry a metadata part and a media part.")

    metadata = json.loads(_body_of(sections[0]) or b"{}")
    return metadata, _body_of(sections[1])


def _body_of(section: bytes) -> bytes:
    """Strip a part's headers and the single line break that precedes the next boundary.

    Only one trailing break is removed: stripping all of them would silently truncate any
    payload that legitimately ends in a newline, and the checksum would be computed over the
    truncated bytes, so the corruption would pass the client's own verification.
    """
    for separator in (b"\r\n\r\n", b"\n\n"):
        _, found, remainder = section.partition(separator)
        if not found:
            continue
        for line_break in (b"\r\n", b"\n"):
            if remainder.endswith(line_break):
                return remainder[: -len(line_break)]
        return remainder
    return b""
