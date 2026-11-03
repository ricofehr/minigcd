"""Filestore: regional instances only, 1 TiB to 9.75 TiB, by direct peering."""

from __future__ import annotations

import pytest

from .conftest import PROJECT

FS = f"/file/v1/projects/{PROJECT}/locations/u-france-east1"
NETWORK = f"projects/{PROJECT}/global/networks/vpc"


def _instance(**overrides) -> dict:
    return {
        "tier": "REGIONAL",
        "fileShares": [{"name": "share1", "capacityGb": "1024"}],
        "networks": [{"network": NETWORK, "modes": ["MODE_IPV4"]}],
        "labels": {"example": "basic"},
        **overrides,
    }


def _rule(response) -> str:
    return response.json()["error"]["details"][0]["rule"]


class TestInstances:
    def test_instance_round_trip(self, client):
        operation = client.post(f"{FS}/instances?instanceId=files", json=_instance()).json()
        assert operation["done"] is True
        assert operation["response"]["@type"].endswith("filestore.v1.Instance")
        read = client.get(f"{FS}/instances/files").json()
        assert read["state"] == "READY"
        assert read["fileShares"] == _instance()["fileShares"]
        network = read["networks"][0]
        assert network["network"] == NETWORK
        assert network["connectMode"] == "DIRECT_PEERING"
        assert network["ipAddresses"] and network["reservedIpRange"]
        assert len(client.get(f"{FS}/instances").json()["instances"]) == 1

    def test_the_address_falls_in_a_client_reserved_range(self, client):
        networks = [{"network": NETWORK, "reservedIpRange": "10.0.0.0/29"}]
        client.post(f"{FS}/instances?instanceId=files", json=_instance(networks=networks))
        network = client.get(f"{FS}/instances/files").json()["networks"][0]
        assert network["ipAddresses"] == ["10.0.0.2"]

    def test_the_operation_can_be_polled(self, client):
        name = client.post(f"{FS}/instances?instanceId=files", json=_instance()).json()["name"]
        assert client.get(f"/file/v1/{name}").json()["done"] is True

    def test_patch_and_delete(self, client):
        client.post(f"{FS}/instances?instanceId=files", json=_instance())
        shares = [{"name": "share1", "capacityGb": "2048"}]
        client.patch(f"{FS}/instances/files?updateMask=fileShares", json={"fileShares": shares})
        assert client.get(f"{FS}/instances/files").json()["fileShares"] == shares
        assert client.delete(f"{FS}/instances/files").json()["done"] is True
        assert client.get(f"{FS}/instances/files").status_code == 404

    @pytest.mark.parametrize(
        ("overrides", "rule"),
        [
            ({"tier": "BASIC_HDD"}, "filestore-tier"),
            ({"fileShares": [{"name": "s", "capacityGb": "10240"}]}, "filestore-capacity"),
            (
                {"networks": [{"network": NETWORK, "connectMode": "PRIVATE_SERVICE_ACCESS"}]},
                "filestore-networking",
            ),
        ],
    )
    def test_s3ns_rules(self, client, overrides, rule):
        response = client.post(f"{FS}/instances?instanceId=x", json=_instance(**overrides))
        assert _rule(response) == rule

    def test_a_patch_cannot_grow_past_the_range(self, client):
        client.post(f"{FS}/instances?instanceId=files", json=_instance())
        response = client.patch(
            f"{FS}/instances/files?updateMask=fileShares",
            json={"fileShares": [{"name": "share1", "capacityGb": "10240"}]},
        )
        assert _rule(response) == "filestore-capacity"

    @pytest.mark.parametrize("location", ["u-france-east1-a", "europe-west9"])
    def test_zones_and_other_regions_are_refused(self, client, location):
        response = client.post(
            f"/file/v1/projects/{PROJECT}/locations/{location}/instances?instanceId=x",
            json=_instance(),
        )
        assert _rule(response) == "single-region"

    def test_file_shares_and_networks_are_required(self, client):
        response = client.post(f"{FS}/instances?instanceId=x", json=_instance(fileShares=[]))
        assert response.status_code == 400
