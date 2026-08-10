"""API Discovery Service — generated from the catalog and the live route table.

The point of these assertions is that a discovery document cannot drift from what the
emulator actually serves: the method list comes from the routers, not a hand-written table.
"""

from __future__ import annotations

import pytest

from minis3ns.domain import catalog

BASE = "/discovery/v1"


class TestDirectory:
    def test_every_emulated_api_is_listed(self, client):
        body = client.get(f"{BASE}/apis").json()
        assert body["kind"] == "discovery#directoryList"
        listed = {item["name"] for item in body["items"]}
        assert listed == {service.key for service in catalog.emulated()}

    def test_the_directory_can_be_filtered_by_name(self, client):
        body = client.get(f"{BASE}/apis?name=cloudkms").json()
        assert [item["name"] for item in body["items"]] == ["cloudkms"]

    def test_each_entry_points_at_its_own_document(self, client):
        entry = next(
            item for item in client.get(f"{BASE}/apis").json()["items"] if item["name"] == "storage"
        )
        assert entry["discoveryRestUrl"].endswith("/discovery/v1/apis/storage/v1/rest")
        assert client.get(entry["discoveryRestUrl"].split("4599", 1)[1]).status_code == 200


class TestRestDescription:
    def test_the_document_describes_the_universe(self, client):
        body = client.get(f"{BASE}/apis/storage/v1/rest").json()
        assert body["kind"] == "discovery#restDescription"
        assert body["universeDomain"] == "s3nsapis.fr"
        assert body["id"] == "storage:v1"

    def test_the_base_url_matches_the_attachment_mode(self, client):
        """In endpoint-override mode the native root is unreachable; the synthetic one is."""
        body = client.get(f"{BASE}/apis/pubsub/v1/rest").json()
        assert body["basePath"] == "/pubsub/v1/"
        assert body["baseUrl"].endswith("/pubsub/v1/")

    def test_methods_come_from_the_live_route_table(self, client):
        methods = client.get(f"{BASE}/apis/cloudkms/v1/rest").json()["methods"]
        assert methods
        assert any(entry["httpMethod"] == "POST" for entry in methods.values())
        assert all(entry["id"].startswith("cloudkms.") for entry in methods.values())

    def test_path_parameters_are_named(self, client):
        methods = client.get(f"{BASE}/apis/sqladmin/v1beta4/rest").json()["methods"]
        entry = next(
            value
            for value in methods.values()
            if value["path"].endswith("projects/{project}/instances")
        )
        assert entry["parameterOrder"] == ["project"]

    @pytest.mark.parametrize(
        ("api", "version"), [("nope", "v1"), ("storage", "v99"), ("cloudkms", "v2")]
    )
    def test_an_unknown_api_or_version_is_not_found(self, client, api, version):
        assert client.get(f"{BASE}/apis/{api}/{version}/rest").status_code == 404

    def test_the_document_carries_the_common_query_parameters(self, client):
        parameters = client.get(f"{BASE}/apis/storage/v1/rest").json()["parameters"]
        assert set(parameters) == {"alt", "prettyPrint", "quotaUser"}
