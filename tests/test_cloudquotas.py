"""Cloud Quotas: quota preferences, granted as asked, inside the S3NS region."""

from __future__ import annotations

from .conftest import PROJECT

CQ = f"/cloudquotas/v1/projects/{PROJECT}/locations/global"


def _preference(**dimensions) -> dict:
    return {
        "service": "compute.googleapis.com",
        "quotaId": "CPUS-per-project-region",
        "quotaConfig": {"preferredValue": "64"},
        "dimensions": dimensions or {"region": "u-france-east1"},
        "justification": "Cap the sandbox",
        "contactEmail": "ops@example.fr",
    }


def _rule(response) -> str:
    return response.json()["error"]["details"][0]["rule"]


class TestQuotaPreferences:
    def test_preference_round_trip(self, client):
        response = client.post(f"{CQ}/quotaPreferences?quotaPreferenceId=cpus", json=_preference())
        assert response.status_code == 200, response.text
        read = client.get(f"{CQ}/quotaPreferences/cpus").json()
        assert read["name"] == f"projects/{PROJECT}/locations/global/quotaPreferences/cpus"
        assert read["quotaConfig"]["preferredValue"] == "64"
        assert read["quotaConfig"]["grantedValue"] == "64"
        assert read["dimensions"] == {"region": "u-france-east1"}
        assert read["reconciling"] is False
        assert len(client.get(f"{CQ}/quotaPreferences").json()["quotaPreferences"]) == 1

    def test_a_region_dimension_outside_s3ns_is_refused(self, client):
        response = client.post(
            f"{CQ}/quotaPreferences?quotaPreferenceId=x", json=_preference(region="europe-west9")
        )
        assert _rule(response) == "single-region"

    def test_a_zone_dimension_in_the_region_passes(self, client):
        response = client.post(
            f"{CQ}/quotaPreferences?quotaPreferenceId=x", json=_preference(zone="u-france-east1-b")
        )
        assert response.status_code == 200

    def test_patch_regrants_the_new_value(self, client):
        client.post(f"{CQ}/quotaPreferences?quotaPreferenceId=cpus", json=_preference())
        patched = client.patch(
            f"{CQ}/quotaPreferences/cpus?updateMask=quotaConfig.preferredValue",
            json={"quotaConfig": {"preferredValue": "128"}},
        ).json()
        assert patched["quotaConfig"]["grantedValue"] == "128"
        assert patched["service"] == "compute.googleapis.com"

    def test_an_unprefixed_project_is_refused(self, client):
        response = client.post(
            "/cloudquotas/v1/projects/demo-project/locations/global/quotaPreferences"
            "?quotaPreferenceId=x",
            json=_preference(),
        )
        assert _rule(response) == "project-prefix"

    def test_a_nested_parent_is_refused(self, client):
        response = client.post(
            "/cloudquotas/v1/folders/1/x/locations/global/quotaPreferences?quotaPreferenceId=x",
            json=_preference(),
        )
        assert response.status_code == 400

    def test_a_preferred_value_is_required(self, client):
        body = {**_preference(), "quotaConfig": {}}
        response = client.post(f"{CQ}/quotaPreferences?quotaPreferenceId=x", json=body)
        assert response.status_code == 400
