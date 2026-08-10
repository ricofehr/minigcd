"""Artifact Registry — control plane only, three formats, standard repositories."""

from __future__ import annotations

import pytest

from .conftest import PROJECT

LOCATION = "u-france-east1"
BASE = f"/artifactregistry/v1/projects/{PROJECT}/locations/{LOCATION}"


@pytest.fixture
def repository(client) -> str:
    response = client.post(
        f"{BASE}/repositories?repositoryId=images",
        json={"format": "DOCKER", "description": "application images"},
    )
    assert response.status_code == 200
    return f"{BASE}/repositories/images"


class TestRepositories:
    def test_create_returns_a_finished_operation(self, client, repository):
        del repository
        body = client.post(f"{BASE}/repositories?repositoryId=other", json={"format": "APT"}).json()
        assert body["done"] is True
        assert body["response"]["format"] == "APT"

    def test_registry_uri_uses_the_s3ns_domain(self, client, repository):
        uri = client.get(repository).json()["registryUri"]
        assert uri == f"{LOCATION}-docker.s3nsregistry.fr/demo-project/images"
        assert "pkg.dev" not in uri

    def test_defaults_are_returned(self, client, repository):
        body = client.get(repository).json()
        assert body["mode"] == "STANDARD_REPOSITORY"
        assert body["sizeBytes"] == "0"

    def test_docker_config_is_echoed_only_when_it_was_sent(self, client, repository):
        """A block the configuration never declared is permanent `tofu plan` drift."""
        assert "dockerConfig" not in client.get(repository).json()
        client.post(
            f"{BASE}/repositories?repositoryId=immutable",
            json={"format": "DOCKER", "dockerConfig": {"immutableTags": True}},
        )
        body = client.get(f"{BASE}/repositories/immutable").json()
        assert body["dockerConfig"] == {"immutableTags": True}

    def test_list_patch_and_delete(self, client, repository):
        assert len(client.get(f"{BASE}/repositories").json()["repositories"]) == 1
        assert client.patch(repository, json={"description": "new"}).json()["description"] == "new"
        assert client.delete(repository).json()["done"] is True
        assert client.get(repository).status_code == 404

    def test_duplicate_is_rejected(self, client, repository):
        del repository
        response = client.post(f"{BASE}/repositories?repositoryId=images", json={})
        assert response.status_code == 409

    def test_repository_id_is_required(self, client):
        assert client.post(f"{BASE}/repositories", json={"format": "DOCKER"}).status_code == 400

    def test_iam_policy_round_trips(self, client, repository):
        policy = {
            "policy": {"bindings": [{"role": "roles/artifactregistry.reader", "members": ["a"]}]}
        }
        assert client.post(f"{repository}:setIamPolicy", json=policy).status_code == 200
        assert client.get(f"{repository}:getIamPolicy").json()["bindings"][0]["members"] == ["a"]


class TestPackagesAndTags:
    def test_package_version_and_tag_lifecycle(self, client, repository):
        client.post(f"{repository}/packages?packageId=api")
        client.post(f"{repository}/packages/api/versions?versionId=sha256:abc")
        client.post(
            f"{repository}/packages/api/tags?tagId=v1",
            json={
                "version": f"projects/{PROJECT}/locations/{LOCATION}"
                f"/repositories/images/packages/api/versions/sha256:abc"
            },
        )
        assert len(client.get(f"{repository}/packages").json()["packages"]) == 1
        assert len(client.get(f"{repository}/packages/api/versions").json()["versions"]) == 1
        assert client.get(f"{repository}/packages/api/tags/v1").json()["name"].endswith("/v1")
        assert client.delete(f"{repository}/packages/api/tags/v1").status_code == 200

    def test_docker_images_are_derived_from_versions(self, client, repository):
        client.post(f"{repository}/packages?packageId=api")
        client.post(f"{repository}/packages/api/versions?versionId=sha256:abc")
        images = client.get(f"{repository}/dockerImages").json()["dockerImages"]
        assert images[0]["uri"].endswith("/images/api@sha256:abc")

    def test_deleting_a_repository_removes_its_packages(self, client, repository):
        client.post(f"{repository}/packages?packageId=api")
        client.delete(repository)
        client.post(f"{BASE}/repositories?repositoryId=images", json={"format": "DOCKER"})
        assert client.get(f"{repository}/packages").json()["packages"] == []

    def test_tag_on_an_absent_package_is_not_found(self, client, repository):
        response = client.post(f"{repository}/packages/ghost/tags?tagId=v1", json={})
        assert response.status_code == 404

    def test_tag_id_is_required(self, client, repository):
        client.post(f"{repository}/packages?packageId=api")
        assert client.post(f"{repository}/packages/api/tags", json={}).status_code == 400


class TestS3nsRestrictions:
    @pytest.mark.parametrize("repository_format", ["DOCKER", "APT", "YUM"])
    def test_the_three_available_formats(self, client, repository_format):
        response = client.post(
            f"{BASE}/repositories?repositoryId=repo-{repository_format.lower()}",
            json={"format": repository_format},
        )
        assert response.status_code == 200

    @pytest.mark.parametrize("repository_format", ["NPM", "MAVEN", "PYTHON", "GO", "KFP"])
    def test_other_formats_are_refused(self, client, repository_format):
        response = client.post(
            f"{BASE}/repositories?repositoryId=repo-x", json={"format": repository_format}
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "artifact-format"

    @pytest.mark.parametrize("mode", ["REMOTE_REPOSITORY", "VIRTUAL_REPOSITORY"])
    def test_only_standard_repositories_exist(self, client, mode):
        response = client.post(
            f"{BASE}/repositories?repositoryId=repo-x", json={"format": "DOCKER", "mode": mode}
        )
        assert response.json()["error"]["details"][0]["rule"] == "artifact-mode"

    def test_cleanup_policies_are_refused(self, client):
        response = client.post(
            f"{BASE}/repositories?repositoryId=repo-x",
            json={"format": "DOCKER", "cleanupPolicies": {"delete-old": {"action": "DELETE"}}},
        )
        assert response.json()["error"]["details"][0]["rule"] == "artifact-cleanup"

    def test_cleanup_policies_are_refused_on_patch_too(self, client, repository):
        response = client.patch(
            repository, json={"cleanupPolicies": {"delete-old": {"action": "DELETE"}}}
        )
        assert response.json()["error"]["details"][0]["rule"] == "artifact-cleanup"

    def test_the_format_is_refused_when_sent_as_an_enum_number(self, client):
        """``google-cloud-artifact-registry`` sends ``3`` for NPM, not ``"NPM"``."""
        response = client.post(f"{BASE}/repositories?repositoryId=repo-x", json={"format": 3})
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "artifact-format"

    def test_docker_as_an_enum_number_is_accepted(self, client):
        response = client.post(f"{BASE}/repositories?repositoryId=repo-int", json={"format": 1})
        assert response.status_code == 200
        assert response.json()["response"]["format"] == "DOCKER"

    def test_a_remote_mode_as_an_enum_number_is_refused(self, client):
        response = client.post(
            f"{BASE}/repositories?repositoryId=repo-y", json={"format": 1, "mode": 3}
        )
        assert response.json()["error"]["details"][0]["rule"] == "artifact-mode"

    def test_a_google_cloud_region_is_refused(self, client):
        response = client.post(
            f"/artifactregistry/v1/projects/{PROJECT}/locations/europe-west1/repositories"
            "?repositoryId=repo-x",
            json={"format": "DOCKER"},
        )
        assert response.json()["error"]["details"][0]["rule"] == "single-region"
