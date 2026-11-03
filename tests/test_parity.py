"""The S3NS parity guardrails — the behaviour that distinguishes minis3ns from a GCP emulator.

Each test names a documented Cloud de Confiance restriction and asserts the emulator fails
the request locally instead of letting it reach a deploy.
"""

from __future__ import annotations

import logging

import pytest

from minis3ns.application.parity import ParityMode, ParityRules
from minis3ns.domain import catalog
from minis3ns.domain.errors import InvalidArgument, S3nsUnsupported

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


class TestCatalogCompletionRules:
    """One case per rule added when the rest of the S3NS catalog was emulated.

    Each names a restriction from that product's ``tpc-differences`` page.
    """

    def test_kms_global_location_is_accepted(self):
        """``global`` exists in Cloud KMS, and contains only ``u-france-east1``."""
        STRICT.check_kms_location("global")
        STRICT.check_kms_location("u-france-east1")

    def test_kms_rejects_a_google_region(self):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_kms_location("europe-west1")
        assert raised.value.rule == "single-region"

    @pytest.mark.parametrize("level", ["HSM", "HSM_SINGLE_TENANT", "EXTERNAL", "EXTERNAL_VPC"])
    def test_only_software_keys_exist(self, level):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_protection_level(level)
        assert raised.value.rule == "kms-protection-level"

    def test_software_protection_and_an_absent_level_pass(self):
        STRICT.check_protection_level("SOFTWARE")
        STRICT.check_protection_level(None)

    @pytest.mark.parametrize("version", ["SQLSERVER_2019_STANDARD", "SQLSERVER_2022_ENTERPRISE"])
    def test_cloud_sql_for_sql_server_is_refused(self, version):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_database_version(version)
        assert raised.value.rule == "sql-engine"

    @pytest.mark.parametrize("version", ["POSTGRES_16", "MYSQL_8_0", None])
    def test_supported_engines_pass(self, version):
        STRICT.check_database_version(version)

    def test_only_enterprise_plus_exists(self):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_sql_edition("ENTERPRISE")
        assert raised.value.rule == "sql-edition"

    def test_sql_tier_names_the_available_shapes(self):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_sql_tier("db-n1-standard-1")
        assert "db-perf-optimized-C-176" in raised.value.message

    @pytest.mark.parametrize("storage", ["PD_SSD", "PD_HDD"])
    def test_cloud_sql_has_no_persistent_disk(self, storage):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_sql_storage(storage)
        assert raised.value.rule == "sql-storage"

    def test_iam_auth_for_a_service_account_is_allowed(self):
        STRICT.check_sql_iam_user_type("CLOUD_IAM_SERVICE_ACCOUNT")
        with pytest.raises(S3nsUnsupported):
            STRICT.check_sql_iam_user_type("CLOUD_IAM_USER")

    @pytest.mark.parametrize("repository_format", ["MAVEN", "PYTHON", "GO"])
    def test_artifact_registry_offers_four_formats(self, repository_format):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_repository_format(repository_format)
        assert raised.value.rule == "artifact-format"

    @pytest.mark.parametrize("repository_format", ["DOCKER", "NPM", "APT", "YUM"])
    def test_the_available_formats_pass(self, repository_format):
        STRICT.check_repository_format(repository_format)

    @pytest.mark.parametrize("repository_format", ["APT", "YUM"])
    def test_remote_repositories_are_refused_for_os_packages(self, repository_format):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_repository_mode(repository_format, "REMOTE_REPOSITORY")
        assert raised.value.rule == "artifact-mode"

    @pytest.mark.parametrize("repository_format", ["DOCKER", "NPM"])
    @pytest.mark.parametrize("mode", ["REMOTE_REPOSITORY", "VIRTUAL_REPOSITORY"])
    def test_remote_and_virtual_pass_for_docker_and_npm(self, repository_format, mode):
        STRICT.check_repository_mode(repository_format, mode)

    def test_an_unknown_format_is_left_to_the_format_rule(self):
        STRICT.check_repository_mode("MAVEN", "STANDARD_REPOSITORY")

    def test_a_workforce_provider_must_map_posix_username(self):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_workforce_attribute_mapping({"google.subject": "assertion.sub"})
        assert raised.value.rule == "federation-posix-username"
        assert "SSH" in raised.value.message
        STRICT.check_workforce_attribute_mapping(
            {"google.subject": "assertion.sub", "google.posix_username": "x"}
        )

    def test_public_dns_zones_are_refused(self):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_zone_visibility("public")
        assert raised.value.rule == "dns-visibility"
        STRICT.check_zone_visibility("private")

    def test_global_load_balancer_resources_are_refused(self):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_regional_scope("backend services", "global")
        assert raised.value.rule == "load-balancer-scope"
        STRICT.check_regional_scope("backend services", "region")

    def test_standard_network_tier_is_refused(self):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_network_tier("STANDARD")
        assert raised.value.rule == "network-tier"
        STRICT.check_network_tier("PREMIUM")

    def test_backend_buckets_are_refused(self):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_backend({"group": "projects/p/global/backendBuckets/static"})
        assert raised.value.rule == "backend-type"
        STRICT.check_backend({"group": "projects/p/zones/z/instanceGroups/ig"})

    def test_managed_certificates_are_refused(self):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_managed_certificate({"managed": {"domains": ["x.fr"]}})
        assert raised.value.rule == "certificate-manager"
        STRICT.check_managed_certificate({"type": "SELF_MANAGED"})

    def test_cloud_armor_enterprise_features_are_refused(self):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_security_policy(
                {"adaptiveProtectionConfig": {"layer7DdosDefenseConfig": {"enable": True}}}
            )
        assert raised.value.rule == "armor-tier"

    def test_adaptive_protection_turned_off_is_not_a_violation(self):
        """The Terraform provider emits the block with ``enable = false``; that is not a use."""
        STRICT.check_security_policy(
            {"adaptiveProtectionConfig": {"layer7DdosDefenseConfig": {"enable": False}}}
        )

    def test_a_plain_cloud_armor_policy_passes(self):
        STRICT.check_security_policy(
            {"type": "CLOUD_ARMOR", "rules": [{"priority": 1, "action": "deny(403)"}]}
        )

    def test_ngfw_enterprise_features_are_refused(self):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_firewall_policy_rule({"tlsInspect": True})
        assert raised.value.rule == "ngfw-tier"
        STRICT.check_firewall_policy_rule({"action": "allow"})

    @pytest.mark.parametrize("interconnect_type", ["DEDICATED", "PARTNER", None])
    def test_dedicated_and_partner_interconnect_exist(self, interconnect_type):
        STRICT.check_interconnect_type(interconnect_type)

    def test_other_interconnect_types_are_refused(self):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_interconnect_type("IT_PRIVATE")
        assert raised.value.rule == "interconnect-type"
        assert "network-connectivity/docs/interconnect/tpc-differences" in raised.value.message

    def test_cross_cloud_interconnect_is_refused(self):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_cross_cloud_interconnect("aws-eu-west-3")
        assert raised.value.rule == "interconnect-type"
        assert "Cross-Cloud" in raised.value.message
        STRICT.check_cross_cloud_interconnect(None)

    def test_perimeter_bridges_are_refused(self):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_perimeter_type("PERIMETER_TYPE_BRIDGE")
        assert raised.value.rule == "vpc-sc-bridge"
        STRICT.check_perimeter_type("PERIMETER_TYPE_REGULAR")

    def test_perimeter_services_are_limited_to_the_supported_apis(self):
        STRICT.check_perimeter_services(["storage.s3nsapis.fr", "bigquery.s3nsapis.fr"])
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_perimeter_services(["run.s3nsapis.fr"])
        assert raised.value.rule == "vpc-sc-service"

    def test_essential_contacts_and_access_approval_can_be_restricted(self):
        STRICT.check_perimeter_services(
            ["essentialcontacts.s3nsapis.fr", "accessapproval.s3nsapis.fr"]
        )

    def test_service_usage_can_no_longer_be_restricted(self):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_perimeter_services(["serviceusage.s3nsapis.fr"])
        assert raised.value.rule == "vpc-sc-service"
        assert "twenty supported APIs" in raised.value.message

    def test_perimeter_services_follow_the_universe(self):
        """The supported list is catalog keys, so it survives a different universe domain."""
        from minis3ns.domain.universe import Universe

        rules = ParityRules(universe=Universe(api_domain="example.test"))
        rules.check_perimeter_services(["storage.example.test"])
        with pytest.raises(S3nsUnsupported):
            rules.check_perimeter_services(["storage.s3nsapis.fr"])

    @pytest.mark.parametrize(
        "rule",
        [
            {"ingressFrom": {"identities": ["serviceAccount:a@b.fr"]}},
            {"ingressFrom": {"identityType": "ANY_SERVICE_ACCOUNT"}},
            {"egressFrom": {"sources": [{"resource": "//compute/networks/vpc"}]}},
            {"ingressTo": {"operations": [{"methodSelectors": [{"method": "get"}]}]}},
        ],
    )
    def test_perimeter_rules_cannot_name_what_s3ns_forbids(self, rule):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_perimeter_rule(rule)
        assert raised.value.rule == "vpc-sc-rule"

    def test_a_user_identity_in_a_perimeter_rule_passes(self):
        STRICT.check_perimeter_rule({"ingressFrom": {"identities": ["user:a@example.fr"]}})

    @pytest.mark.parametrize(
        ("method", "argument"),
        [
            ("check_protection_level", "HSM"),
            ("check_database_version", "SQLSERVER_2019_STANDARD"),
            ("check_repository_format", "MAVEN"),
            ("check_zone_visibility", "public"),
            ("check_network_tier", "STANDARD"),
            ("check_interconnect_type", "IT_PRIVATE"),
            ("check_workforce_attribute_mapping", {"google.subject": "assertion.sub"}),
        ],
    )
    def test_warn_mode_downgrades_every_new_rule(self, caplog, method, argument):
        rules = ParityRules(mode=ParityMode.WARN)
        with caplog.at_level(logging.WARNING, logger="minis3ns.parity"):
            getattr(rules, method)(argument)
        assert "Cloud de Confiance" in caplog.text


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

    def test_enabling_a_catalogued_but_unemulated_product_succeeds(self, client):
        response = client.post(
            f"/serviceusage/v1/projects/{PROJECT}/services/secretmanager.s3nsapis.fr:enable"
        )
        assert response.status_code == 200

    def test_catalogued_but_unimplemented_product_returns_unimplemented(self, client):
        """``Availability.PLANNED`` answers 501 rather than a confusing 404 or a refusal."""
        response = client.get(f"/bigtableadmin/v2/projects/{PROJECT}/instances")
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

    @pytest.mark.parametrize(
        ("api", "method", "path", "body"),
        [
            (
                "secretmanager",
                "get",
                "/secretmanager/v1/projects/{p}/secrets/s/versions/1:access",
                None,
            ),
            ("storagetransfer", "post", "/storagetransfer/v1/transferJobs", {"projectId": "{p}"}),
            ("essentialcontacts", "get", "/essentialcontacts/v1/projects/{p}/contacts/c", None),
        ],
    )
    def test_resource_name_and_project_id_routes_are_gated(self, client, api, method, path, body):
        """The gate also reads ``projects/<p>`` inside a resource name, and a body projectId."""
        client.post("/cloudresourcemanager/v3/projects", json={"projectId": PROJECT})
        kwargs = {"json": {k: v.format(p=PROJECT) for k, v in body.items()}} if body else {}
        response = getattr(client, method)(path.format(p=PROJECT), **kwargs)
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "service-usage"
        assert f"{api}.s3nsapis.fr" in response.json()["error"]["message"]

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
        "machine_type",
        ["e2-medium", "n1-standard-1", "n2-standard-4", "a3-highgpu-8g", "c4-standard-288-metal"],
    )
    def test_machine_types_outside_the_catalogue_are_refused(self, machine_type):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_machine_type(machine_type)
        assert raised.value.rule == "machine-type"
        assert "C3" in raised.value.message
        assert "S3NS recommends C3 or C4" in raised.value.message
        assert "C4, C3, M3, A3" in raised.value.message

    @pytest.mark.parametrize("machine_type", ["t2a-standard-4", "c4a-standard-8"])
    def test_arm_machine_types_say_why(self, machine_type):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_machine_type(machine_type)
        assert raised.value.rule == "architecture"
        assert "Arm" in raised.value.message

    @pytest.mark.parametrize(
        "machine_type",
        [
            "c4-standard-8",
            "c4-highmem-288",
            "c3-standard-4",
            "c3-highmem-176",
            "m3-ultramem-32",
            "a3-edgegpu-8g-nolssd",
            "a3-highgpu-2g-nolssd",
        ],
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

    @pytest.mark.parametrize("machine_type", ["c3-standard-4", "c4-standard-8"])
    def test_h100_on_a_non_a3_machine_is_refused(self, machine_type):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_accelerator("nvidia-h100-80gb", machine_type)
        assert raised.value.rule == "accelerator"
        assert "a3-edgegpu-8g-nolssd" in raised.value.message
        assert "a3-highgpu-8g-nolssd" in raised.value.message

    @pytest.mark.parametrize("machine_type", ["a3-edgegpu-8g-nolssd", "a3-highgpu-1g-nolssd"])
    def test_h100_on_an_a3_passes(self, machine_type):
        STRICT.check_accelerator("nvidia-h100-80gb", machine_type)

    def test_arm_images_are_refused(self):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_image_architecture("ARM64")
        assert raised.value.rule == "architecture"

    def test_x86_images_pass(self):
        STRICT.check_image_architecture("X86_64")
        STRICT.check_image_architecture(None)

    def test_preemptible_is_refused_and_points_to_spot(self):
        with pytest.raises(S3nsUnsupported) as raised:
            STRICT.check_scheduling({"preemptible": True})
        assert raised.value.rule == "cost-optimization"
        assert "SPOT" in raised.value.message

    def test_standard_and_spot_provisioning_pass(self):
        STRICT.check_scheduling({"provisioningModel": "STANDARD"})
        STRICT.check_scheduling({"provisioningModel": "SPOT"})
        STRICT.check_scheduling({"provisioningModel": "SPOT", "preemptible": True})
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

    def test_spot_vm_is_accepted_with_spot_defaults(self, client, network):
        del network
        response = client.post(
            f"{COMPUTE}/zones/{ZONE}/instances",
            json=self._instance("vm-1", scheduling={"provisioningModel": "SPOT"}),
        )
        assert response.status_code == 200
        scheduling = client.get(f"{COMPUTE}/zones/{ZONE}/instances/vm-1").json()["scheduling"]
        assert scheduling["provisioningModel"] == "SPOT"
        assert scheduling["onHostMaintenance"] == "TERMINATE"
        assert scheduling["automaticRestart"] is False

    @pytest.mark.parametrize(
        "scheduling",
        [
            {"provisioningModel": "SPOT", "onHostMaintenance": "MIGRATE"},
            {"provisioningModel": "SPOT", "automaticRestart": True},
        ],
    )
    def test_spot_vm_that_migrates_or_restarts_is_invalid(self, client, network, scheduling):
        del network
        response = client.post(
            f"{COMPUTE}/zones/{ZONE}/instances", json=self._instance("vm-1", scheduling=scheduling)
        )
        assert response.status_code == 400
        assert response.json()["error"]["status"] == "INVALID_ARGUMENT"

    def test_terraform_spot_sample_with_preemptible_is_accepted(self, client, network):
        del network
        scheduling = {
            "provisioningModel": "SPOT",
            "preemptible": True,
            "automaticRestart": False,
            "onHostMaintenance": "TERMINATE",
        }
        response = client.post(
            f"{COMPUTE}/zones/{ZONE}/instances", json=self._instance("vm-1", scheduling=scheduling)
        )
        assert response.status_code == 200

    def test_preemptible_vm(self, client, network):
        del network
        response = client.post(
            f"{COMPUTE}/zones/{ZONE}/instances",
            json=self._instance("vm-1", scheduling={"preemptible": True}),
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

    def test_gpu_on_an_a3_high_is_accepted(self, client, network):
        del network
        response = client.post(
            f"{COMPUTE}/zones/{ZONE}/instances",
            json=self._instance(
                "vm-gpu",
                machineType="a3-highgpu-2g-nolssd",
                guestAccelerators=[{"acceleratorType": "nvidia-h100-80gb", "acceleratorCount": 2}],
            ),
        )
        assert response.status_code == 200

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
                "scheduling": {"preemptible": True},
                "networkInterfaces": [{"network": "vpc-main"}],
                "disks": [{"initializeParams": {"diskType": "pd-balanced"}}],
            },
        )
        assert response.status_code == 200


def _rule_of(check, *args) -> str:
    with pytest.raises(S3nsUnsupported) as raised:
        check(*args)
    return raised.value.rule


class TestServicePlatformRules:
    """The rules the infra-modules repository raises for the 2026-10 catalog additions."""

    @pytest.mark.parametrize(
        "template",
        [
            {"nodeSelector": {"accelerator": "nvidia-l4"}},
            {"containers": [{"resources": {"limits": {"nvidia.com/gpu": "1"}}}]},
        ],
    )
    def test_run_gpus_are_refused(self, template):
        assert _rule_of(STRICT.check_run_template, template) == "run-accelerator"

    def test_run_gen1_is_refused_and_gen2_passes(self):
        gen1 = {"executionEnvironment": "EXECUTION_ENVIRONMENT_GEN1"}
        assert _rule_of(STRICT.check_run_template, gen1) == "run-execution-environment"
        STRICT.check_run_template({"executionEnvironment": "EXECUTION_ENVIRONMENT_GEN2"})

    def test_run_connector_is_refused_and_direct_vpc_passes(self):
        connector = {"vpcAccess": {"connector": "projects/p/locations/l/connectors/c"}}
        assert _rule_of(STRICT.check_run_template, connector) == "run-vpc-egress"
        STRICT.check_run_template({"vpcAccess": {"networkInterfaces": [{"network": "vpc"}]}})

    def test_run_iap_and_long_names_are_refused(self):
        assert _rule_of(STRICT.check_run_service, "web", {"iapEnabled": True}) == "run-iap"
        assert _rule_of(STRICT.check_run_service, "a" * 51, {}) == "run-service-name"
        STRICT.check_run_service("a" * 50, {})

    @pytest.mark.parametrize(
        "authorization", [{"useDefault": True}, {"policy": "projects/p/platforms/x/policies/y"}]
    )
    def test_run_binary_authorization_is_refused(self, authorization):
        resource = {"binaryAuthorization": authorization}
        assert _rule_of(STRICT.check_run_resource, resource) == "run-binary-authorization"

    def test_user_managed_secret_replication_is_refused(self):
        replication = {"userManaged": {"replicas": [{"location": "u-france-east1"}]}}
        assert _rule_of(STRICT.check_secret_replication, replication) == "secret-replication"
        STRICT.check_secret_replication({"automatic": {}})

    @pytest.mark.parametrize(
        ("instance", "rule"),
        [
            ({"tier": "BASIC_HDD"}, "filestore-tier"),
            ({"fileShares": [{"capacityGb": "10240"}]}, "filestore-capacity"),
            ({"fileShares": [{"capacityGb": "512"}]}, "filestore-capacity"),
            ({"networks": [{"connectMode": "PRIVATE_SERVICE_ACCESS"}]}, "filestore-networking"),
        ],
    )
    def test_filestore_rules(self, instance, rule):
        assert _rule_of(STRICT.check_filestore_instance, instance) == rule

    def test_a_regional_filestore_instance_passes(self):
        STRICT.check_filestore_instance(
            {
                "tier": "REGIONAL",
                "fileShares": [{"capacityGb": "1024"}, {"capacityGb": 9984}],
                "networks": [{"network": "vpc"}, {"connectMode": "DIRECT_PEERING"}],
            }
        )

    def test_regional_only_products_refuse_zones(self):
        assert _rule_of(STRICT.check_regional_location, "u-france-east1-a") == "single-region"
        STRICT.check_regional_location("u-france-east1")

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
    def test_composer_rules(self, config, rule):
        assert _rule_of(STRICT.check_composer_config, config) == rule

    def test_a_composer_3_environment_passes(self):
        STRICT.check_composer_config(
            {
                "softwareConfig": {"imageVersion": "composer-3-airflow-2.11.1-build.22"},
                "environmentSize": "ENVIRONMENT_SIZE_LARGE",
                "resilienceMode": "HIGH_RESILIENCE",
            }
        )

    @pytest.mark.parametrize(
        "source", ["azureBlobStorageDataSource", "httpDataSource", "awsS3DataSource"]
    )
    def test_refused_transfer_sources(self, source):
        job = {"transferSpec": {source: {}}}
        assert _rule_of(STRICT.check_transfer_job, job) == "transfer-source"

    def test_event_driven_transfers_are_refused(self):
        job = {"eventStream": {"name": "projects/p/subscriptions/s"}}
        assert _rule_of(STRICT.check_transfer_job, job) == "transfer-event-driven"

    def test_agent_sources_pass(self):
        STRICT.check_transfer_job({"transferSpec": {"posixDataSource": {"rootDirectory": "/srv"}}})
        STRICT.check_transfer_job({"transferSpec": {"awsS3CompatibleDataSource": {}}})

    def test_technical_incidents_is_refused(self):
        contact = {"notificationCategorySubscriptions": ["SECURITY", "TECHNICAL_INCIDENTS"]}
        assert _rule_of(STRICT.check_contact_categories, contact) == "contacts-category"
        STRICT.check_contact_categories({"notificationCategorySubscriptions": ["ALL"]})

    def test_enum_numbers_are_read_like_names(self):
        """The generated REST clients send ``enum-encoding=int``."""
        gen1 = {"executionEnvironment": 1}
        assert _rule_of(STRICT.check_run_template, gen1) == "run-execution-environment"
        incidents = {"notificationCategorySubscriptions": [10]}
        assert _rule_of(STRICT.check_contact_categories, incidents) == "contacts-category"
        STRICT.check_contact_categories({"notificationCategorySubscriptions": [6, 9]})
        STRICT.check_filestore_instance({"tier": 8, "networks": [{"connectMode": 1}]})
        STRICT.check_composer_config({"environmentSize": 3, "resilienceMode": 1})
        assert _rule_of(STRICT.check_filestore_instance, {"tier": 3}) == "filestore-tier"

    @pytest.mark.parametrize(
        ("check", "payload"),
        [
            ("check_run_template", {"containers": [{"resources": "big"}]}),
            ("check_run_template", {"nodeSelector": "gpu"}),
            ("check_run_resource", {"binaryAuthorization": "on"}),
            ("check_filestore_instance", {"fileShares": [{"capacityGb": "big"}]}),
            ("check_filestore_instance", {"fileShares": ["x"]}),
            ("check_composer_config", {"softwareConfig": {"imageVersion": 3}}),
            ("check_transfer_job", {"transferSpec": "x"}),
            ("check_contact_categories", {"notificationCategorySubscriptions": [{}]}),
        ],
    )
    def test_wrongly_typed_fields_are_invalid_arguments(self, check, payload):
        with pytest.raises(InvalidArgument):
            getattr(STRICT, check)(payload)

    @pytest.mark.parametrize("dimensions", [{"region": "europe-west9"}, {"zone": "europe-west9-a"}])
    def test_quota_dimensions_outside_the_region(self, dimensions):
        assert _rule_of(STRICT.check_quota_dimensions, dimensions) == "single-region"

    def test_quota_dimensions_in_the_region_pass(self):
        STRICT.check_quota_dimensions({"region": "u-france-east1", "zone": "u-france-east1-b"})
