"""Managed Service for Apache Airflow: Composer 3, Large, high resilience."""

from __future__ import annotations

import pytest

from .conftest import PROJECT

PARENT = f"projects/{PROJECT}/locations/u-france-east1"
MA = f"/composer/v1/{PARENT}"
IMAGE = "composer-3-airflow-2.11.1-build.22"


def _environment(name: str = "airflow", **config) -> dict:
    return {
        "name": f"{PARENT}/environments/{name}",
        "labels": {"example": "basic"},
        "config": {
            "softwareConfig": {"imageVersion": IMAGE},
            "environmentSize": "ENVIRONMENT_SIZE_LARGE",
            "resilienceMode": "HIGH_RESILIENCE",
            **config,
        },
    }


def _rule(response) -> str:
    return response.json()["error"]["details"][0]["rule"]


class TestEnvironments:
    def test_environment_round_trip(self, client):
        operation = client.post(f"{MA}/environments", json=_environment()).json()
        assert operation["done"] is True
        assert operation["metadata"]["state"] == "SUCCEEDED"
        read = client.get(f"{MA}/environments/airflow").json()
        assert read["state"] == "RUNNING"
        assert read["config"]["softwareConfig"] == {"imageVersion": IMAGE}
        assert read["config"]["airflowUri"].startswith("https://")
        assert read["config"]["dagGcsPrefix"].startswith("gs://")
        assert len(client.get(f"{MA}/environments").json()["environments"]) == 1

    def test_size_and_resilience_default_to_the_only_values(self, client):
        body = {"name": f"{PARENT}/environments/a", "config": {}}
        client.post(f"{MA}/environments", json=body)
        config = client.get(f"{MA}/environments/a").json()["config"]
        assert config["environmentSize"] == "ENVIRONMENT_SIZE_LARGE"
        assert config["resilienceMode"] == "HIGH_RESILIENCE"

    def test_a_nested_patch_keeps_the_rest_of_the_config(self, client):
        client.post(f"{MA}/environments", json=_environment())
        before = client.get(f"{MA}/environments/airflow").json()["config"]
        client.patch(
            f"{MA}/environments/airflow?updateMask=config.softwareConfig.pypiPackages",
            json={"config": {"softwareConfig": {"pypiPackages": {"numpy": ""}}}},
        )
        after = client.get(f"{MA}/environments/airflow").json()["config"]
        assert after["softwareConfig"] == {"imageVersion": IMAGE, "pypiPackages": {"numpy": ""}}
        assert after["airflowUri"] == before["airflowUri"]

    def test_delete(self, client):
        client.post(f"{MA}/environments", json=_environment())
        assert client.delete(f"{MA}/environments/airflow").json()["done"] is True
        assert client.get(f"{MA}/environments/airflow").status_code == 404

    @pytest.mark.parametrize(
        ("config", "rule"),
        [
            (
                {"softwareConfig": {"imageVersion": "composer-2.9.7-airflow-2.9.3"}},
                "composer-version",
            ),
            ({"environmentSize": "ENVIRONMENT_SIZE_SMALL"}, "composer-size"),
            ({"resilienceMode": "STANDARD_RESILIENCE"}, "composer-resilience"),
        ],
    )
    def test_s3ns_rules(self, client, config, rule):
        response = client.post(f"{MA}/environments", json=_environment(**config))
        assert _rule(response) == rule

    def test_a_patch_cannot_lower_the_resilience(self, client):
        client.post(f"{MA}/environments", json=_environment())
        response = client.patch(
            f"{MA}/environments/airflow?updateMask=config.resilienceMode",
            json={"config": {"resilienceMode": "STANDARD_RESILIENCE"}},
        )
        assert _rule(response) == "composer-resilience"

    def test_another_region_is_refused(self, client):
        parent = f"projects/{PROJECT}/locations/europe-west1"
        body = {"name": f"{parent}/environments/a", "config": {}}
        response = client.post(f"/composer/v1/{parent}/environments", json=body)
        assert _rule(response) == "single-region"

    @pytest.mark.parametrize(
        "name",
        [
            "projects/x/locations/y/environments/a",
            f"{PARENT}/environments/",
            f"{PARENT}/environments/a/b",
        ],
    )
    def test_the_name_must_be_an_environment_under_the_parent(self, client, name):
        assert (
            client.post(f"{MA}/environments", json={"name": name, "config": {}}).status_code == 400
        )

    def test_clearing_one_masked_leaf_keeps_its_siblings(self, client):
        client.post(f"{MA}/environments", json=_environment())
        client.patch(
            f"{MA}/environments/airflow?updateMask=config.softwareConfig.pypiPackages", json={}
        )
        config = client.get(f"{MA}/environments/airflow").json()["config"]
        assert config["softwareConfig"] == {"imageVersion": IMAGE}
