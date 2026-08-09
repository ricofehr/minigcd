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
        response = client.get(f"/sqladmin/v1beta4/projects/{PROJECT}/instances")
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


ZONE = "u-france-east1-a"
REGION = "u-france-east1"
COMPUTE = f"/compute/v1/projects/{PROJECT}"
CONTAINER = f"/container/v1/projects/{PROJECT}/locations/{REGION}"


class TestComputeParityRules:
    """Each rule reproduces a restriction from documentation.s3ns.fr/compute/docs/tpc-differences."""

    @pytest.mark.parametrize(
        "machine_type", ["e2-medium", "n1-standard-1", "n2-standard-4", "a3-highgpu-8g"]
    )
    def test_machine_types_outside_the_catalogue_are_refused(self, machine_type):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_machine_type(machine_type)
        assert raised.value.rule == "machine-type"
        assert "C3" in raised.value.message
        assert "S3NS recommends C3" in raised.value.message

    @pytest.mark.parametrize("machine_type", ["t2a-standard-4", "c4a-standard-8"])
    def test_arm_machine_types_say_why(self, machine_type):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_machine_type(machine_type)
        assert raised.value.rule == "architecture"
        assert "Arm" in raised.value.message

    @pytest.mark.parametrize(
        "machine_type",
        ["c3-standard-4", "c3-highmem-176", "m3-ultramem-32", "a3-edgegpu-8g-nolssd"],
    )
    def test_catalogued_machine_types_pass(self, machine_type):
        STRICT.check_machine_type(machine_type)

    @pytest.mark.parametrize("disk_type", ["pd-balanced", "pd-ssd", "hyperdisk-extreme"])
    def test_non_hyperdisk_types_are_refused(self, disk_type):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_disk_type(disk_type)
        assert raised.value.rule == "disk-type"
        assert "hyperdisk-balanced" in raised.value.message

    def test_disk_type_accepts_a_full_resource_url(self):
        STRICT.check_disk_type(f"projects/p/zones/{ZONE}/diskTypes/hyperdisk-balanced")

    def test_unknown_accelerators_are_refused(self):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_accelerator("nvidia-tesla-t4", "a3-edgegpu-8g-nolssd")
        assert raised.value.rule == "accelerator"
        assert "TPUs are not available" in raised.value.message

    def test_h100_on_a_non_a3_machine_is_refused(self):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_accelerator("nvidia-h100-80gb", "c3-standard-4")
        assert raised.value.rule == "accelerator"
        assert "a3-edgegpu-8g-nolssd" in raised.value.message

    def test_h100_on_the_edge_a3_passes(self):
        STRICT.check_accelerator("nvidia-h100-80gb", "a3-edgegpu-8g-nolssd")

    def test_arm_images_are_refused(self):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_image_architecture("ARM64")
        assert raised.value.rule == "architecture"

    def test_x86_images_pass(self):
        STRICT.check_image_architecture("X86_64")
        STRICT.check_image_architecture(None)

    @pytest.mark.parametrize("scheduling", [{"provisioningModel": "SPOT"}, {"preemptible": True}])
    def test_cost_saving_provisioning_is_refused(self, scheduling):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_scheduling(scheduling)
        assert raised.value.rule == "cost-optimization"

    def test_standard_provisioning_passes(self):
        STRICT.check_scheduling({"provisioningModel": "STANDARD"})
        STRICT.check_scheduling({})

    def test_confidential_compute_is_refused(self):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_confidential({"enableConfidentialCompute": True})
        assert raised.value.rule == "confidential"
        assert "Shielded VM" in raised.value.message

    def test_the_absent_default_network_is_explained(self):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_network_exists(False, "default")
        assert raised.value.rule == "default-network"
        assert "No default network is created" in raised.value.message

    def test_gke_standard_is_refused(self):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_cluster_mode(False)
        assert raised.value.rule == "cluster-mode"
        assert "Autopilot" in raised.value.message

    @pytest.mark.parametrize("channel", ["RAPID", "UNSPECIFIED"])
    def test_unavailable_release_channels_are_refused(self, channel):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_release_channel(channel)
        assert raised.value.rule == "release-channel"

    @pytest.mark.parametrize("channel", ["STABLE", "REGULAR", None])
    def test_available_release_channels_pass(self, channel):
        STRICT.check_release_channel(channel)


class TestComputeParityOverHttp:
    """The same rules, reached the way a client would reach them."""

    @pytest.fixture
    def network(self, client):
        client.post(f"{COMPUTE}/global/networks", json={"name": "vpc-main"})
        return "vpc-main"

    def _instance(self, name, **overrides):
        body = {
            "name": name,
            "machineType": "c3-standard-4",
            "networkInterfaces": [{"network": "vpc-main"}],
        }
        body.update(overrides)
        return body

    def test_creating_a_vm_without_a_network_explains_the_missing_default(self, client):
        response = client.post(
            f"{COMPUTE}/zones/{ZONE}/instances",
            json={"name": "vm-1", "machineType": "c3-standard-4"},
        )
        assert response.status_code == 400
        error = response.json()["error"]
        assert error["details"][0]["rule"] == "default-network"
        assert "No default network is created" in error["message"]

    def test_unavailable_machine_type(self, client, network):
        del network
        response = client.post(
            f"{COMPUTE}/zones/{ZONE}/instances",
            json=self._instance("vm-1", machineType="e2-medium"),
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "machine-type"

    def test_spot_vm(self, client, network):
        del network
        response = client.post(
            f"{COMPUTE}/zones/{ZONE}/instances",
            json=self._instance("vm-1", scheduling={"provisioningModel": "SPOT"}),
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "cost-optimization"

    def test_confidential_vm(self, client, network):
        del network
        response = client.post(
            f"{COMPUTE}/zones/{ZONE}/instances",
            json=self._instance(
                "vm-1", confidentialInstanceConfig={"enableConfidentialCompute": True}
            ),
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "confidential"

    def test_gpu_on_the_wrong_machine_type(self, client, network):
        del network
        response = client.post(
            f"{COMPUTE}/zones/{ZONE}/instances",
            json=self._instance(
                "vm-1",
                guestAccelerators=[{"acceleratorType": "nvidia-h100-80gb", "acceleratorCount": 8}],
            ),
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "accelerator"

    def test_gpu_on_the_edge_a3_is_accepted(self, client, network):
        del network
        response = client.post(
            f"{COMPUTE}/zones/{ZONE}/instances",
            json=self._instance(
                "vm-gpu",
                machineType="a3-edgegpu-8g-nolssd",
                guestAccelerators=[{"acceleratorType": "nvidia-h100-80gb", "acceleratorCount": 8}],
            ),
        )
        assert response.status_code == 200

    def test_persistent_disk_type(self, client):
        response = client.post(
            f"{COMPUTE}/zones/{ZONE}/disks", json={"name": "d1", "type": "pd-balanced"}
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "disk-type"

    def test_a_google_cloud_zone_is_refused(self, client):
        response = client.get(f"{COMPUTE}/zones/europe-west9-a/machineTypes")
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "single-region"

    def test_gke_standard_cluster(self, client, network):
        del network
        response = client.post(f"{CONTAINER}/clusters", json={"cluster": {"name": "std"}})
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "cluster-mode"

    def test_gke_route_based_cluster(self, client, network):
        """Its own rule: telling the user to enable Autopilot when it is already on is worse
        than saying nothing."""
        response = client.post(
            f"{CONTAINER}/clusters",
            json={
                "cluster": {
                    "name": "routed",
                    "autopilot": {"enabled": True},
                    "network": network,
                    "ipAllocationPolicy": {"useIpAliases": False},
                }
            },
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "vpc-native"

    def test_gke_rapid_channel(self, client, network):
        response = client.post(
            f"{CONTAINER}/clusters",
            json={
                "cluster": {
                    "name": "rapid",
                    "autopilot": {"enabled": True},
                    "network": network,
                    "releaseChannel": {"channel": "RAPID"},
                }
            },
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "release-channel"

    def test_warn_mode_lets_a_google_cloud_shaped_vm_through(self, lenient_client):
        lenient_client.post(f"{COMPUTE}/global/networks", json={"name": "vpc-main"})
        response = lenient_client.post(
            f"{COMPUTE}/zones/{ZONE}/instances",
            json={
                "name": "vm-gcp",
                "machineType": "e2-medium",
                "scheduling": {"provisioningModel": "SPOT"},
                "networkInterfaces": [{"network": "vpc-main"}],
                "disks": [{"initializeParams": {"diskType": "pd-balanced"}}],
            },
        )
        assert response.status_code == 200
