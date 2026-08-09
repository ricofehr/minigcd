"""Conformance fixtures: a real uvicorn server plus the real Google client libraries.

These tests are the ones that matter. Everything else drives the emulator with handcrafted
HTTP; here the stock ``google-cloud-*`` clients do the talking, which is the only way to know
the wire format is right — including the universe-domain validation that trips up naive
endpoint overrides.
"""

from __future__ import annotations

import socket
import threading
import time
from typing import Iterator

import pytest

pytest.importorskip("google.cloud.storage", reason="needs the 'conformance' extra")

from minis3ns.config import Settings  # noqa: E402
from minis3ns.context import build_context  # noqa: E402
from minis3ns.domain.universe import S3NS  # noqa: E402
from minis3ns.infrastructure.grpc.pubsub_server import serve as serve_grpc  # noqa: E402
from minis3ns.infrastructure.http.gateway import create_app  # noqa: E402

PROJECT = "s3ns:demo-project"
STARTUP_TIMEOUT_SECONDS = 15.0


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="session")
def emulator() -> Iterator[dict[str, object]]:
    import uvicorn

    port, grpc_port = _free_port(), _free_port()
    context = build_context(Settings(host="127.0.0.1", port=port, grpc_port=grpc_port))
    server = uvicorn.Server(
        uvicorn.Config(create_app(context), host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)
    if not server.started:
        raise RuntimeError("minis3ns did not start within the timeout")

    grpc_server = serve_grpc(context, f"127.0.0.1:{grpc_port}")

    yield {
        "endpoint": f"http://127.0.0.1:{port}",
        "grpc_endpoint": f"127.0.0.1:{grpc_port}",
        "context": context,
    }

    server.should_exit = True
    thread.join(timeout=5)
    if grpc_server is not None:
        grpc_server.stop(0)


@pytest.fixture
def endpoint(emulator) -> str:
    return str(emulator["endpoint"])


@pytest.fixture
def credentials():
    """Anonymous credentials pinned to the S3NS universe.

    Google client libraries compare ``credentials.universe_domain`` with the client's
    configured ``universe_domain`` and abort on mismatch, so both sides have to agree — the
    single most common reason a naive endpoint override fails against a sovereign cloud.
    """
    from google.auth.credentials import AnonymousCredentials

    anonymous = AnonymousCredentials()
    anonymous._universe_domain = S3NS.api_domain
    return anonymous
