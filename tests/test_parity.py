"""The S3NS parity guardrails — the behaviour that distinguishes minis3ns from a GCP emulator.

Each test names a documented Cloud de Confiance restriction and asserts the emulator fails
the request locally instead of letting it reach a deploy.
"""

from __future__ import annotations

import logging

import pytest

from minis3ns.application.parity import ParityMode, ParityRules
from minis3ns.domain import catalog
from minis3ns.domain.errors import S3nsUnsupported

from .conftest import PROJECT

STRICT = ParityRules(mode=ParityMode.STRICT)


class TestParityRules:
    @pytest.mark.parametrize("location", ["EU", "US", "ASIA", "nam4"])
    def test_multi_region_locations_are_refused(self, location):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_location(location)
        assert raised.value.rule == "single-region"
        assert "multi-region" in raised.value.message

    @pytest.mark.parametrize("location", ["europe-west9", "us-central1"])
    def test_other_google_regions_are_refused(self, location):
        with pytest.raises(S3nsUnsupported):
            STRICT.check_location(location)

    @pytest.mark.parametrize("location", ["u-france-east1", "U-FRANCE-EAST1", "u-france-east1-c"])
    def test_s3ns_locations_pass(self, location):
        STRICT.check_location(location)

    def test_absent_location_is_not_a_violation(self):
        STRICT.check_location(None)

    def test_project_id_needs_the_universe_prefix(self):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_project_id("demo-project")
        assert raised.value.rule == "project-prefix"
        assert "s3ns:demo-project" in raised.value.message

    def test_off_catalog_products_are_refused(self):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_service_available(None, "spanner.s3nsapis.fr")
        assert raised.value.rule == "catalog"

    def test_catalogued_products_pass(self):
        STRICT.check_service_available(catalog.get("storage"), "storage.s3nsapis.fr")

    def test_disabled_service_is_refused(self):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_service_enabled(False, "storage.s3nsapis.fr")
        assert raised.value.rule == "service-usage"

    def test_warn_mode_logs_instead_of_raising(self, caplog):
        rules = ParityRules(mode=ParityMode.WARN)
        with caplog.at_level(logging.WARNING, logger="minis3ns.parity"):
            rules.check_location("EU")
        assert "multi-region" in caplog.text

    def test_off_mode_is_silent(self, caplog):
        rules = ParityRules(mode=ParityMode.OFF)
        with caplog.at_level(logging.WARNING, logger="minis3ns.parity"):
            rules.check_location("EU")
        assert caplog.text == ""

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            (None, ParityMode.STRICT),
            ("", ParityMode.STRICT),
            ("warn", ParityMode.WARN),
            ("OFF", ParityMode.OFF),
            ("nonsense", ParityMode.STRICT),
        ],
    )
    def test_mode_parsing_defaults_to_strict(self, raw, expected):
        assert ParityMode.parse(raw) == expected


class TestParityOverHttp:
    def test_multi_region_bucket_is_rejected_with_a_parity_detail(self, client):
        response = client.post(
            f"/storage/v1/b?project={PROJECT}", json={"name": "eu-bucket", "location": "EU"}
        )
        assert response.status_code == 400
        error = response.json()["error"]
        assert error["status"] == "FAILED_PRECONDITION"
        assert error["details"][0]["rule"] == "single-region"
        assert "documentation.s3ns.fr" in error["details"][0]["documentation"]

    def test_project_without_the_prefix_is_rejected(self, client):
        response = client.post(
            "/cloudresourcemanager/v3/projects", json={"projectId": "other-project"}
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "project-prefix"

    def test_enabling_a_product_s3ns_does_not_offer_is_rejected(self, client):
        response = client.post(
            f"/serviceusage/v1/projects/{PROJECT}/services/spanner.s3nsapis.fr:enable"
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "catalog"

    def test_catalogued_but_unimplemented_product_returns_unimplemented(self, client):
        response = client.get("/compute/v1/projects/p/zones")
        assert response.status_code == 501
        assert response.json()["error"]["status"] == "UNIMPLEMENTED"
        assert "not yet emulated" in response.json()["error"]["message"]

    def test_warn_mode_lets_a_multi_region_bucket_through(self, lenient_client):
        response = lenient_client.post(
            f"/storage/v1/b?project={PROJECT}", json={"name": "eu-bucket", "location": "EU"}
        )
        assert response.status_code == 200
        assert response.json()["location"] == "EU"


class TestServiceUsageGate:
    """S3NS refuses calls to APIs the project has not enabled — the gate must be wired up.

    Projects the emulator auto-creates have everything enabled (the developer never asked for
    a project); projects created explicitly through Resource Manager only get the default
    APIs, which is where the missing 'gcloud services enable' actually bites.
    """

    def test_explicit_project_starts_with_only_the_default_apis(self, client):
        client.post("/cloudresourcemanager/v3/projects", json={"projectId": PROJECT})
        response = client.post(f"/storage/v1/b?project={PROJECT}", json={"name": "gated-bucket"})
        assert response.status_code == 400
        error = response.json()["error"]
        assert error["details"][0]["rule"] == "service-usage"
        assert "gcloud services enable storage.s3nsapis.fr" in error["message"]

    def test_enabling_the_api_unblocks_it(self, client):
        client.post("/cloudresourcemanager/v3/projects", json={"projectId": PROJECT})
        client.post(f"/serviceusage/v1/projects/{PROJECT}/services/storage.s3nsapis.fr:enable")
        response = client.post(f"/storage/v1/b?project={PROJECT}", json={"name": "gated-bucket"})
        assert response.status_code == 200

    def test_disabling_an_api_blocks_it_again(self, client):
        client.post(f"/storage/v1/b?project={PROJECT}", json={"name": "first-bucket"})
        client.post(f"/serviceusage/v1/projects/{PROJECT}/services/storage.s3nsapis.fr:disable")
        response = client.post(f"/storage/v1/b?project={PROJECT}", json={"name": "second-bucket"})
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "service-usage"

    def test_service_usage_itself_is_never_gated(self, client):
        """Otherwise a disabled API could never be switched back on."""
        client.post("/cloudresourcemanager/v3/projects", json={"projectId": PROJECT})
        client.post(
            f"/serviceusage/v1/projects/{PROJECT}/services/serviceusage.s3nsapis.fr:disable"
        )
        response = client.post(
            f"/serviceusage/v1/projects/{PROJECT}/services/storage.s3nsapis.fr:enable"
        )
        assert response.status_code == 200

    def test_auto_created_projects_are_fully_enabled(self, client):
        """No explicit createProject, so the developer is not made to bootstrap anything."""
        assert (
            client.post(f"/storage/v1/b?project={PROJECT}", json={"name": "auto"}).status_code
            == 200
        )
        assert (
            client.post(
                f"/bigquery/v2/projects/{PROJECT}/datasets",
                json={"datasetReference": {"datasetId": "auto"}},
            ).status_code
            == 200
        )

    def test_warn_mode_does_not_gate(self, lenient_client):
        lenient_client.post("/cloudresourcemanager/v3/projects", json={"projectId": PROJECT})
        response = lenient_client.post(
            f"/storage/v1/b?project={PROJECT}", json={"name": "ungated-bucket"}
        )
        assert response.status_code == 200
