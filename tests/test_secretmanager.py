"""Secret Manager: global and regional secrets, versions and their payloads."""

from __future__ import annotations

import base64

import pytest

from minis3ns.interfaces.generators import terraform_provider

from .conftest import PROJECT

SM = f"/secretmanager/v1/projects/{PROJECT}"
REGIONAL = f"{SM}/locations/u-france-east1"
AUTOMATIC = {"replication": {"automatic": {}}}


def _data(text: str) -> str:
    return base64.b64encode(text.encode()).decode()


@pytest.fixture
def secret(client) -> str:
    response = client.post(f"{SM}/secrets?secretId=api-key", json=AUTOMATIC)
    assert response.status_code == 200, response.text
    return f"{SM}/secrets/api-key"


class TestSecrets:
    def test_global_secret_round_trip(self, client):
        body = {
            **AUTOMATIC,
            "rotation": {"rotationPeriod": "7776000s", "nextRotationTime": "2030-01-01T00:00:00Z"},
            "topics": [{"name": f"projects/{PROJECT}/topics/rotation"}],
            "labels": {"env": "prod"},
        }
        created = client.post(f"{SM}/secrets?secretId=api-key", json=body).json()
        assert created["name"] == f"projects/{PROJECT}/secrets/api-key"
        read = client.get(f"{SM}/secrets/api-key").json()
        for field in ("replication", "rotation", "topics", "labels"):
            assert read[field] == body[field]
        assert "createTime" in read and "etag" in read

    def test_regional_secret(self, client):
        response = client.post(f"{REGIONAL}/secrets?secretId=token", json={"labels": {}})
        assert response.status_code == 200, response.text
        name = f"projects/{PROJECT}/locations/u-france-east1/secrets/token"
        assert client.get(f"{REGIONAL}/secrets/token").json()["name"] == name
        assert [s["name"] for s in client.get(f"{REGIONAL}/secrets").json()["secrets"]] == [name]

    def test_global_and_regional_lists_are_separate(self, client, secret):
        del secret
        client.post(f"{REGIONAL}/secrets?secretId=token", json={})
        assert len(client.get(f"{SM}/secrets").json()["secrets"]) == 1

    @pytest.mark.parametrize("secret_id", ["s/versions/9", "", "a" * 256, "a.b"])
    def test_invalid_secret_ids_are_refused(self, client, secret_id):
        """A slash would nest one secret's versions under another's."""
        response = client.post(f"{SM}/secrets", params={"secretId": secret_id}, json=AUTOMATIC)
        assert response.status_code == 400
        assert response.json()["error"]["status"] == "INVALID_ARGUMENT"

    @pytest.mark.parametrize("ttl", ["1e400s", "1e15s", "soon"])
    def test_an_unusable_ttl_is_an_invalid_argument(self, client, ttl):
        response = client.post(f"{SM}/secrets?secretId=x", json={**AUTOMATIC, "ttl": ttl})
        assert response.status_code == 400

    def test_a_mask_cannot_strip_the_name(self, client, secret):
        client.patch(f"{secret}?updateMask=name,createTime", json={})
        assert client.get(secret).json()["name"] == f"projects/{PROJECT}/secrets/api-key"

    def test_a_global_secret_needs_replication(self, client):
        assert client.post(f"{SM}/secrets?secretId=x", json={}).status_code == 400

    def test_user_managed_replication_is_refused(self, client):
        response = client.post(
            f"{SM}/secrets?secretId=x",
            json={"replication": {"userManaged": {"replicas": [{"location": "u-france-east1"}]}}},
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "secret-replication"

    @pytest.mark.parametrize("location", ["europe-west9", "u-france-east1-a"])
    def test_a_regional_secret_outside_the_region_is_refused(self, client, location):
        response = client.post(f"{SM}/locations/{location}/secrets?secretId=x", json={})
        assert response.json()["error"]["details"][0]["rule"] == "single-region"

    def test_an_unprefixed_project_is_refused(self, client):
        response = client.post(
            "/secretmanager/v1/projects/demo-project/secrets?secretId=x", json=AUTOMATIC
        )
        assert response.json()["error"]["details"][0]["rule"] == "project-prefix"

    def test_patch_with_an_update_mask(self, client, secret):
        patched = client.patch(
            f"{secret}?updateMask=labels,rotation.next_rotation_time",
            json={
                "labels": {"env": "qa"},
                "rotation": {"nextRotationTime": "2031-01-01T00:00:00Z"},
            },
        ).json()
        assert patched["labels"] == {"env": "qa"}
        assert patched["rotation"] == {"nextRotationTime": "2031-01-01T00:00:00Z"}
        assert patched["replication"] == {"automatic": {}}

    def test_ttl_becomes_an_expire_time(self, client):
        created = client.post(f"{SM}/secrets?secretId=x", json={**AUTOMATIC, "ttl": "3600s"}).json()
        assert "ttl" not in created and "expireTime" in created

    def test_delete_removes_the_versions(self, client, secret):
        client.post(f"{secret}:addVersion", json={"payload": {"data": _data("a")}})
        assert client.delete(secret).status_code == 200
        assert client.get(secret).status_code == 404
        client.post(f"{SM}/secrets?secretId=api-key", json=AUTOMATIC)
        assert client.get(f"{secret}/versions").json()["versions"] == []

    def test_delete_after_a_version_was_destroyed(self, client, secret):
        """Terraform destroys the version first; the secret's delete then has to succeed."""
        client.post(f"{secret}:addVersion", json={"payload": {"data": _data("a")}})
        client.post(f"{secret}/versions/1:destroy")
        assert client.delete(secret).status_code == 200

    def test_iam(self, client, secret):
        policy = {"bindings": [{"role": "roles/secretmanager.secretAccessor", "members": []}]}
        client.post(f"{secret}:setIamPolicy", json={"policy": policy})
        assert client.get(f"{secret}:getIamPolicy").json()["bindings"] == policy["bindings"]


class TestVersions:
    def test_access_latest_returns_the_newest_payload(self, client, secret):
        client.post(f"{secret}:addVersion", json={"payload": {"data": _data("one")}})
        second = client.post(f"{secret}:addVersion", json={"payload": {"data": _data("two")}})
        assert second.json()["name"].endswith("/versions/2")
        accessed = client.get(f"{secret}/versions/latest:access").json()
        assert accessed["name"].endswith("/versions/2")
        assert base64.b64decode(accessed["payload"]["data"]) == b"two"

    def test_a_disabled_latest_version_is_refused_not_skipped(self, client, secret):
        """``latest`` is the newest version created; disabling it does not roll back."""
        client.post(f"{secret}:addVersion", json={"payload": {"data": _data("one")}})
        client.post(f"{secret}:addVersion", json={"payload": {"data": _data("two")}})
        assert client.post(f"{secret}/versions/2:disable").json()["state"] == "DISABLED"
        assert client.get(f"{secret}/versions/latest").json()["name"].endswith("/versions/2")
        response = client.get(f"{secret}/versions/latest:access")
        assert response.json()["error"]["status"] == "FAILED_PRECONDITION"
        assert client.post(f"{secret}/versions/2:enable").json()["state"] == "ENABLED"

    def test_latest_of_a_missing_secret_is_not_found(self, client):
        assert client.get(f"{SM}/secrets/nope/versions/latest:access").status_code == 404

    def test_a_destroyed_version_refuses_access(self, client, secret):
        client.post(f"{secret}:addVersion", json={"payload": {"data": _data("one")}})
        destroyed = client.post(f"{secret}/versions/1:destroy").json()
        assert destroyed["state"] == "DESTROYED" and "destroyTime" in destroyed
        response = client.get(f"{secret}/versions/1:access")
        assert response.status_code == 400
        assert response.json()["error"]["status"] == "FAILED_PRECONDITION"

    def test_checksum_is_echoed(self, client, secret):
        version = client.post(
            f"{secret}:addVersion", json={"payload": {"data": _data("x"), "dataCrc32c": "123"}}
        ).json()
        assert version["clientSpecifiedPayloadChecksum"] is True
        assert client.get(f"{secret}/versions/1:access").json()["payload"]["dataCrc32c"] == "123"

    def test_list_is_newest_first(self, client, secret):
        for text in ("a", "b"):
            client.post(f"{secret}:addVersion", json={"payload": {"data": _data(text)}})
        names = [v["name"] for v in client.get(f"{secret}/versions").json()["versions"]]
        assert names[0].endswith("/2") and names[1].endswith("/1")

    def test_regional_versions_have_no_replication_status(self, client):
        client.post(f"{REGIONAL}/secrets?secretId=token", json={})
        version = client.post(
            f"{REGIONAL}/secrets/token:addVersion", json={"payload": {"data": _data("x")}}
        ).json()
        assert "replicationStatus" not in version

    def test_a_version_needs_data(self, client, secret):
        assert client.post(f"{secret}:addVersion", json={"payload": {}}).status_code == 400


def test_terraform_points_both_secret_endpoints_at_the_emulator():
    block = terraform_provider("localhost", 4599, PROJECT)
    lines = [line for line in block.splitlines() if "secret_manager" in line]
    assert len(lines) == 2
    assert {line.split("=", 1)[1].strip() for line in lines} == {
        '"http://localhost:4599/secretmanager/v1/"'
    }
