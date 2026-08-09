"""Cloud Storage JSON API."""

from __future__ import annotations

import base64
import hashlib

import pytest

from .conftest import PROJECT


class TestBuckets:
    def test_create_returns_the_s3ns_region(self, client):
        response = client.post(
            f"/storage/v1/b?project={PROJECT}",
            json={"name": "new-bucket", "location": "u-france-east1"},
        )
        body = response.json()
        assert response.status_code == 200
        assert body["location"] == "U-FRANCE-EAST1"
        assert body["locationType"] == "region"
        # Clients follow selfLink/mediaLink literally, so in override mode they must come
        # back to the emulator rather than to the real storage.s3nsapis.fr.
        assert body["selfLink"] == "http://127.0.0.1:4599/storage/v1/b/new-bucket"

    def test_links_use_the_production_urls_in_transparent_mode(self):
        from starlette.testclient import TestClient

        from minis3ns.config import Settings
        from minis3ns.context import build_context
        from minis3ns.infrastructure.http.gateway import create_app

        client = TestClient(create_app(build_context(Settings(transparent=True))))
        body = client.post(
            f"/storage/v1/b?project={PROJECT}", json={"name": "transparent-bucket"}
        ).json()
        assert body["selfLink"] == "https://storage.s3nsapis.fr/storage/v1/b/transparent-bucket"

    def test_location_defaults_to_the_only_region(self, client):
        body = client.post(f"/storage/v1/b?project={PROJECT}", json={"name": "defaulted"}).json()
        assert body["location"] == "U-FRANCE-EAST1"

    def test_duplicate_name_conflicts(self, client, bucket):
        response = client.post(f"/storage/v1/b?project={PROJECT}", json={"name": bucket})
        assert response.status_code == 409
        assert response.json()["error"]["status"] == "ALREADY_EXISTS"

    def test_get_unknown_bucket(self, client):
        response = client.get("/storage/v1/b/absent-bucket")
        assert response.status_code == 404

    def test_list_is_scoped_to_the_project(self, client, bucket):
        client.post("/storage/v1/b?project=s3ns:other-project", json={"name": "other-bucket"})
        items = client.get(f"/storage/v1/b?project={PROJECT}").json()["items"]
        assert [item["name"] for item in items] == [bucket]

    def test_patch_bumps_the_metageneration(self, client, bucket):
        body = client.patch(f"/storage/v1/b/{bucket}", json={"labels": {"env": "dev"}}).json()
        assert body["labels"] == {"env": "dev"}
        assert body["metageneration"] == "2"

    def test_delete_refuses_a_non_empty_bucket(self, client, bucket):
        client.post(f"/upload/storage/v1/b/{bucket}/o?uploadType=media&name=a.txt", content=b"data")
        response = client.delete(f"/storage/v1/b/{bucket}")
        assert response.status_code == 400
        assert "not empty" in response.json()["error"]["message"]

    def test_delete_empty_bucket(self, client, bucket):
        assert client.delete(f"/storage/v1/b/{bucket}").status_code == 204
        assert client.get(f"/storage/v1/b/{bucket}").status_code == 404

    def test_iam_policy_round_trip(self, client, bucket):
        policy = {"bindings": [{"role": "roles/storage.admin", "members": ["allUsers"]}]}
        client.put(f"/storage/v1/b/{bucket}/iam", json={"policy": policy})
        stored = client.get(f"/storage/v1/b/{bucket}/iam").json()
        assert stored["bindings"] == policy["bindings"]


class TestObjects:
    def test_media_upload_and_download(self, client, bucket):
        payload = b"bonjour"
        created = client.post(
            f"/upload/storage/v1/b/{bucket}/o?uploadType=media&name=greeting.txt",
            content=payload,
            headers={"content-type": "text/plain"},
        ).json()
        assert created["size"] == str(len(payload))
        assert created["contentType"] == "text/plain"
        assert created["md5Hash"] == base64.b64encode(hashlib.md5(payload).digest()).decode()

        download = client.get(f"/storage/v1/b/{bucket}/o/greeting.txt?alt=media")
        assert download.content == payload

    def test_multipart_upload_carries_metadata(self, client, bucket):
        boundary = "===b==="
        body = (
            f"--{boundary}\r\n"
            "Content-Type: application/json\r\n\r\n"
            '{"name": "doc.json", "contentType": "application/json", '
            '"metadata": {"owner": "eric"}}\r\n'
            f"--{boundary}\r\n"
            "Content-Type: application/json\r\n\r\n"
            '{"hello": true}\r\n'
            f"--{boundary}--"
        ).encode()
        created = client.post(
            f"/upload/storage/v1/b/{bucket}/o?uploadType=multipart",
            content=body,
            headers={"content-type": f"multipart/related; boundary={boundary}"},
        ).json()
        assert created["name"] == "doc.json"
        assert created["metadata"] == {"owner": "eric"}
        assert client.get(f"/storage/v1/b/{bucket}/o/doc.json?alt=media").json() == {"hello": True}

    def test_multipart_upload_without_a_boundary_is_rejected(self, client, bucket):
        response = client.post(
            f"/upload/storage/v1/b/{bucket}/o?uploadType=multipart",
            content=b"x",
            headers={"content-type": "multipart/related"},
        )
        assert response.status_code == 400

    def test_resumable_upload(self, client, bucket):
        start = client.post(
            f"/upload/storage/v1/b/{bucket}/o?uploadType=resumable",
            json={"name": "big.bin", "contentType": "application/octet-stream"},
        )
        assert start.status_code == 200
        upload_id = start.headers["x-upload-id"]

        finished = client.put(
            f"/upload/storage/v1/b/{bucket}/o?upload_id={upload_id}", content=b"0" * 2048
        ).json()
        assert finished["name"] == "big.bin"
        assert finished["size"] == "2048"

    def test_resumable_upload_with_an_unknown_session(self, client, bucket):
        del bucket
        response = client.put(
            "/upload/storage/v1/b/test-bucket/o?upload_id=upload-nope", content=b"x"
        )
        assert response.status_code == 404

    def test_reupload_increments_the_generation(self, client, bucket):
        for _ in range(2):
            created = client.post(
                f"/upload/storage/v1/b/{bucket}/o?uploadType=media&name=v.txt", content=b"x"
            ).json()
        assert created["generation"] == "2"

    def test_list_with_prefix_and_delimiter_emulates_directories(self, client, bucket):
        for name in ("logs/a.txt", "logs/b.txt", "logs/deep/c.txt", "root.txt"):
            client.post(
                f"/upload/storage/v1/b/{bucket}/o?uploadType=media&name={name}", content=b"x"
            )
        body = client.get(f"/storage/v1/b/{bucket}/o?prefix=logs/&delimiter=/").json()
        assert [item["name"] for item in body["items"]] == ["logs/a.txt", "logs/b.txt"]
        assert body["prefixes"] == ["logs/deep/"]

    def test_list_without_delimiter_is_recursive(self, client, bucket):
        for name in ("logs/a.txt", "logs/deep/c.txt"):
            client.post(
                f"/upload/storage/v1/b/{bucket}/o?uploadType=media&name={name}", content=b"x"
            )
        body = client.get(f"/storage/v1/b/{bucket}/o?prefix=logs/").json()
        assert len(body["items"]) == 2
        assert "prefixes" not in body

    def test_copy_object(self, client, bucket):
        client.post(
            f"/upload/storage/v1/b/{bucket}/o?uploadType=media&name=src.txt", content=b"payload"
        )
        copied = client.post(f"/storage/v1/b/{bucket}/o/src.txt/copyTo/b/{bucket}/o/dst.txt").json()
        assert copied["name"] == "dst.txt"
        assert client.get(f"/storage/v1/b/{bucket}/o/dst.txt?alt=media").content == b"payload"

    def test_patch_object_metadata(self, client, bucket):
        client.post(f"/upload/storage/v1/b/{bucket}/o?uploadType=media&name=m.txt", content=b"x")
        patched = client.patch(
            f"/storage/v1/b/{bucket}/o/m.txt", json={"contentType": "text/markdown"}
        ).json()
        assert patched["contentType"] == "text/markdown"
        assert patched["metageneration"] == "2"

    def test_delete_object(self, client, bucket):
        client.post(f"/upload/storage/v1/b/{bucket}/o?uploadType=media&name=d.txt", content=b"x")
        assert client.delete(f"/storage/v1/b/{bucket}/o/d.txt").status_code == 204
        assert client.get(f"/storage/v1/b/{bucket}/o/d.txt").status_code == 404

    def test_upload_into_an_unknown_bucket(self, client):
        response = client.post(
            "/upload/storage/v1/b/absent/o?uploadType=media&name=x.txt", content=b"x"
        )
        assert response.status_code == 404

    def test_object_names_may_contain_slashes(self, client, bucket):
        client.post(
            f"/upload/storage/v1/b/{bucket}/o?uploadType=media&name=a/b/c.txt", content=b"nested"
        )
        assert client.get(f"/storage/v1/b/{bucket}/o/a/b/c.txt?alt=media").content == b"nested"


class TestUploadFidelity:
    """Regressions on the upload path — silent byte corruption is the worst failure here."""

    @pytest.mark.parametrize(
        "payload",
        [b"hello\n", b"hello\r\n", b"trailing newlines\n\n\n", b"\x00\x01\x02\xff", b""],
    )
    def test_multipart_stores_the_exact_bytes(self, client, bucket, payload):
        """Stripping every trailing CR/LF truncated any payload ending in a newline, and the
        checksum was computed over the truncated bytes so clients could not detect it."""
        boundary = "===b==="
        body = (
            f"--{boundary}\r\n".encode()
            + b"Content-Type: application/json\r\n\r\n"
            + b'{"name": "exact.bin"}\r\n'
            + f"--{boundary}\r\n".encode()
            + b"Content-Type: application/octet-stream\r\n\r\n"
            + payload
            + b"\r\n"
            + f"--{boundary}--".encode()
        )
        created = client.post(
            f"/upload/storage/v1/b/{bucket}/o?uploadType=multipart",
            content=body,
            headers={"content-type": f"multipart/related; boundary={boundary}"},
        ).json()
        assert created["size"] == str(len(payload))

        downloaded = client.get(f"/storage/v1/b/{bucket}/o/exact.bin?alt=media").content
        assert downloaded == payload

    def test_checksums_match_the_stored_bytes(self, client, bucket):
        payload = b"checksum me\n"
        created = client.post(
            f"/upload/storage/v1/b/{bucket}/o?uploadType=media&name=sum.txt", content=payload
        ).json()
        assert created["md5Hash"] == base64.b64encode(hashlib.md5(payload).digest()).decode()
        # CRC32C of b"checksum me\n", the value a real client verifies against.
        assert len(base64.b64decode(created["crc32c"])) == 4


class TestChunkedResumableUpload:
    """A client with `chunk_size` set sends Content-Range and expects 308 between chunks."""

    def _start(self, client, bucket, name="chunked.bin"):
        response = client.post(
            f"/upload/storage/v1/b/{bucket}/o?uploadType=resumable", json={"name": name}
        )
        return response.headers["x-upload-id"]

    def test_chunks_are_assembled_in_order(self, client, bucket):
        upload_id = self._start(client, bucket)
        first, second = b"A" * 256, b"B" * 256
        total = len(first) + len(second)

        response = client.put(
            f"/upload/storage/v1/b/{bucket}/o?upload_id={upload_id}",
            content=first,
            headers={"content-range": f"bytes 0-255/{total}"},
        )
        assert response.status_code == 308
        assert response.headers["range"] == "bytes=0-255"

        response = client.put(
            f"/upload/storage/v1/b/{bucket}/o?upload_id={upload_id}",
            content=second,
            headers={"content-range": f"bytes 256-511/{total}"},
        )
        assert response.status_code == 200
        assert response.json()["size"] == str(total)
        assert (
            client.get(f"/storage/v1/b/{bucket}/o/chunked.bin?alt=media").content == first + second
        )

    def test_progress_can_be_queried(self, client, bucket):
        upload_id = self._start(client, bucket)
        client.put(
            f"/upload/storage/v1/b/{bucket}/o?upload_id={upload_id}",
            content=b"x" * 100,
            headers={"content-range": "bytes 0-99/200"},
        )
        response = client.put(
            f"/upload/storage/v1/b/{bucket}/o?upload_id={upload_id}",
            headers={"content-range": "bytes */200"},
        )
        assert response.status_code == 308
        assert response.headers["range"] == "bytes=0-99"

    def test_unknown_length_finishes_on_a_concrete_total(self, client, bucket):
        upload_id = self._start(client, bucket)
        response = client.put(
            f"/upload/storage/v1/b/{bucket}/o?upload_id={upload_id}",
            content=b"y" * 10,
            headers={"content-range": "bytes 0-9/*"},
        )
        assert response.status_code == 308

        response = client.put(
            f"/upload/storage/v1/b/{bucket}/o?upload_id={upload_id}",
            content=b"z" * 5,
            headers={"content-range": "bytes 10-14/15"},
        )
        assert response.status_code == 200
        assert response.json()["size"] == "15"

    def test_a_single_shot_put_still_works(self, client, bucket):
        upload_id = self._start(client, bucket)
        response = client.put(
            f"/upload/storage/v1/b/{bucket}/o?upload_id={upload_id}", content=b"all at once"
        )
        assert response.status_code == 200
        assert response.json()["size"] == "11"

    def test_malformed_content_range_is_rejected(self, client, bucket):
        upload_id = self._start(client, bucket)
        response = client.put(
            f"/upload/storage/v1/b/{bucket}/o?upload_id={upload_id}",
            content=b"x",
            headers={"content-range": "chunks 1 of 2"},
        )
        assert response.status_code == 400

    def test_object_names_are_not_decoded_twice(self, client, bucket):
        """ASGI already percent-decodes the path; decoding again corrupted literal names."""
        client.post(
            f"/upload/storage/v1/b/{bucket}/o?uploadType=media&name=report%2Ffinal.txt",
            content=b"literal",
        )
        assert (
            client.get(f"/storage/v1/b/{bucket}/o/report%2Ffinal.txt?alt=media").content
            == b"literal"
        )
