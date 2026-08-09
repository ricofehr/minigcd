from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from minis3ns.application.parity import ParityMode
from minis3ns.config import Settings
from minis3ns.context import build_context
from minis3ns.infrastructure.http.gateway import create_app

PROJECT = "s3ns:demo-project"
BARE_PROJECT = "demo-project"


@pytest.fixture
def settings() -> Settings:
    return Settings(parity=ParityMode.STRICT, persist=False)


@pytest.fixture
def context(settings: Settings):
    return build_context(settings)


@pytest.fixture
def client(context) -> TestClient:
    return TestClient(create_app(context))


@pytest.fixture
def lenient_client() -> TestClient:
    """A client with the S3NS guardrails downgraded to warnings."""
    context = build_context(Settings(parity=ParityMode.WARN, persist=False))
    return TestClient(create_app(context))


@pytest.fixture
def bucket(client: TestClient) -> str:
    name = "test-bucket"
    response = client.post(
        f"/storage/v1/b?project={PROJECT}", json={"name": name, "location": "u-france-east1"}
    )
    assert response.status_code == 200
    return name
