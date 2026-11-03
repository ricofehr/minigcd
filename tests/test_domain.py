"""Domain layer: the S3NS universe, the catalog and resource-name rules."""

from __future__ import annotations

import pytest

from minis3ns.domain import catalog, machines, names
from minis3ns.domain.errors import InvalidArgument
from minis3ns.domain.iam import IamPolicy
from minis3ns.domain.operation import done_operation
from minis3ns.domain.universe import S3NS, has_project_prefix, strip_project_prefix


class TestUniverse:
    def test_endpoints_use_the_s3ns_api_domain(self):
        assert S3NS.endpoint("storage") == "storage.s3nsapis.fr"

    def test_single_region_with_three_zones(self):
        assert S3NS.region == "u-france-east1"
        assert S3NS.zone_names == (
            "u-france-east1-a",
            "u-france-east1-b",
            "u-france-east1-c",
        )

    @pytest.mark.parametrize("location", ["u-france-east1", "u-france-east1-b"])
    def test_known_locations(self, location):
        assert S3NS.is_known_location(location)

    @pytest.mark.parametrize("location", ["EU", "us-central1", "europe-west9", "nam4"])
    def test_google_cloud_locations_are_unknown(self, location):
        assert not S3NS.is_known_location(location)

    def test_service_account_email_drops_the_universe_prefix(self):
        email = S3NS.service_account_email("dev", "s3ns:demo-project")
        assert email == "dev@demo-project.s3ns.iam.gserviceaccount.com"

    def test_project_prefix_helpers(self):
        assert has_project_prefix("s3ns:demo-project")
        assert not has_project_prefix("demo-project")
        assert strip_project_prefix("s3ns:demo-project") == "demo-project"
        assert strip_project_prefix("demo-project") == "demo-project"


class TestCatalog:
    def test_every_key_is_unique(self):
        keys = [service.key for service in catalog.CATALOG]
        assert len(keys) == len(set(keys))

    def test_emulated_services_have_a_route_prefix(self):
        for service in catalog.emulated():
            assert service.synthetic_root.startswith("/")
            assert service.versions

    def test_resolve_host_maps_the_left_most_label(self):
        service = catalog.resolve_host("storage.s3nsapis.fr")
        assert service is not None and service.key == "storage"

    def test_resolve_host_ignores_other_universes(self):
        assert catalog.resolve_host("storage.googleapis.com") is None

    def test_resolve_host_tolerates_a_port_and_a_suffix_label(self):
        service = catalog.resolve_host("storage-download.s3nsapis.fr:443")
        assert service is not None and service.key == "storage"

    @pytest.mark.parametrize(
        ("path", "expected_key", "expected_native"),
        [
            ("/storage/v1/b", "storage", "/storage/v1/b"),
            ("/upload/storage/v1/b/x/o", "storage", "/upload/storage/v1/b/x/o"),
            ("/pubsub/v1/projects/p/topics/t", "pubsub", "/v1/projects/p/topics/t"),
            ("/sqladmin/v1beta4/projects/p", "sqladmin", "/sql/v1beta4/projects/p"),
            ("/bigquery/v2/projects/p/datasets", "bigquery", "/bigquery/v2/projects/p/datasets"),
            ("/monitoring/v3/projects/p/timeSeries", "monitoring", "/v3/projects/p/timeSeries"),
        ],
    )
    def test_resolve_path_normalises_to_the_native_path(self, path, expected_key, expected_native):
        resolved = catalog.resolve_path(path)
        assert resolved is not None
        service, native = resolved
        assert (service.key, native) == (expected_key, expected_native)

    def test_iam_and_iamcredentials_do_not_collide(self):
        resolved = catalog.resolve_path("/iamcredentials/v1/projects/-/serviceAccounts/x")
        assert resolved is not None and resolved[0].key == "iamcredentials"

    def test_unknown_path_does_not_resolve(self):
        assert catalog.resolve_path("/nope/v1/things") is None

    def test_service_names_match_the_service_usage_identifier(self):
        storage = catalog.get("storage")
        assert storage is not None
        assert catalog.by_service_name("storage.s3nsapis.fr") is storage
        assert catalog.by_service_name("spanner.s3nsapis.fr") is None

    def test_only_the_products_without_a_differences_page_or_terraform_are_planned(self):
        planned = {service.key for service in catalog.CATALOG if not service.is_emulated}
        assert planned == {"aiplatform", "bigtableadmin", "dataproc"}

    def test_every_catalogued_product_resolves_to_an_api_or_says_it_has_none(self):
        """``minis3ns catalog`` has to name every S3NS product, not every endpoint."""
        for product in catalog.PRODUCTS:
            if product.served_by is not None:
                assert catalog.get(product.served_by) is not None, product.title

    def test_compute_serves_the_networking_products(self):
        titles = {product.title for product in catalog.products_served_by("compute")}
        assert {"Google Cloud Armor", "Cloud Load Balancing", "Cloud NAT"} <= titles


class TestNativePathRouting:
    """Nine APIs share the bare ``/v1/projects`` root; only a segment pattern separates them.

    Getting one of these wrong shadows another service, so every new pattern gets a case.
    """

    @pytest.mark.parametrize(
        ("path", "expected_key"),
        [
            ("/v1/locations/global/workforcePools/corp/providers/okta", "iam"),
            ("/v1/projects/p/locations/global/workloadIdentityPools/ci", "iam"),
            ("/v1/projects/p/locations/l/keyRings/r/cryptoKeys/k", "cloudkms"),
            ("/v1/projects/p/locations/l/repositories/repo", "artifactregistry"),
            ("/v1/projects/p/locations/l/namespaces/ns/services/s", "servicedirectory"),
            ("/v1/projects/p/locations/l/reservations/r/assignments", "bigqueryreservation"),
            ("/v1/projects/p/locations/l/capacityCommitments/c", "bigqueryreservation"),
            ("/v1/projects/p/locations/l/catalogs/c/databases/d", "biglake"),
            ("/v1/projects/p/locations/l/clusters/c", "container"),
            ("/v1/accessPolicies/1/servicePerimeters/p", "accesscontextmanager"),
            ("/v1/projects/p/approvalRequests/r", "accessapproval"),
            ("/v1/organizations/1/accessApprovalSettings", "accessapproval"),
            ("/v2/projects/p/policies/constraints/x", "orgpolicy"),
            ("/v2/organizations/1/customConstraints/c", "orgpolicy"),
            ("/dns/v1/projects/p/managedZones", "dns"),
            ("/sql/v1beta4/projects/p/instances", "sqladmin"),
            ("/discovery/v1/apis", "discovery"),
            ("/v1/projects/p/secrets/s/versions/1", "secretmanager"),
            ("/v1/projects/p/locations/l/secrets/s", "secretmanager"),
            ("/v1/projects/p/contacts/c", "essentialcontacts"),
            ("/v1/transferJobs/j", "storagetransfer"),
            ("/v1/projects/p/locations/l/instances/i", "file"),
            ("/v1/projects/p/locations/l/environments/e", "composer"),
            ("/v2/projects/p/locations/l/services/s", "run"),
            ("/v2/projects/p/locations/l/jobs/j/executions/e", "run"),
            ("/v1/projects/p/agentPools/a", "storagetransfer"),
            ("/v1/organizations/1/contacts", "essentialcontacts"),
            ("/v1/projects/p/locations/global/quotaPreferences/q", "cloudquotas"),
        ],
    )
    def test_native_paths_resolve_to_the_right_service(self, path, expected_key):
        resolved = catalog.resolve_path(path)
        assert resolved is not None, path
        assert resolved[0].key == expected_key

    @pytest.mark.parametrize(
        ("path", "expected_key"),
        [
            ("/cloudkms/v1/projects/p/locations/l/keyRings", "cloudkms"),
            ("/servicedirectory/v1/projects/p/locations/l/namespaces", "servicedirectory"),
            ("/orgpolicy/v2/projects/p/policies", "orgpolicy"),
            ("/biglake/v1/projects/p/locations/l/catalogs", "biglake"),
            ("/accessapproval/v1/projects/p/approvalRequests", "accessapproval"),
        ],
    )
    def test_synthetic_roots_win_over_a_coincidental_native_match(self, path, expected_key):
        resolved = catalog.resolve_path(path)
        assert resolved is not None and resolved[0].key == expected_key

    @pytest.mark.parametrize(
        "path",
        [
            "/v1/projects/p/topics/t",
            "/v1/projects/p/subscriptions/s",
            "/v1/projects/p/serviceAccounts/a",
            "/v1/projects/p/services",
            "/v1/projects/p/locations/l/connectors/c",
        ],
    )
    def test_the_new_patterns_do_not_swallow_their_neighbours(self, path):
        assert catalog.resolve_path(path) is None


class TestSyntheticPathNormalisation:
    """The Terraform provider bundles clients that disagree about a ``*_custom_endpoint``.

    Cloud SQL has one of each — a handwritten client that appends ``sql/v1beta4/`` and a
    generated one that appends only ``projects/...`` — so both shapes reach the same endpoint
    and both have to normalise to the same native path. Cloud Monitoring supplies a third,
    appending a version to an endpoint that already carries one. All three were found by
    applying real Terraform against the emulator.
    """

    def test_a_repeated_version_is_collapsed(self):
        """The Cloud Monitoring client turns ``/monitoring/v3/`` into ``/v3/v3/...``."""
        resolved = catalog.resolve_path("/monitoring/v3/v3/projects/p/metricDescriptors")
        assert resolved is not None
        assert resolved == (catalog.get("monitoring"), "/v3/projects/p/metricDescriptors")

    def test_a_version_is_not_inserted_for_a_rootless_service(self):
        """STS serves ``POST /token`` beside ``POST /v1/token``; they are different handlers.

        Inserting the version here rewrote the OAuth2 endpoint into the token-exchange one.
        """
        resolved = catalog.resolve_path("/sts/token")
        assert resolved is not None
        assert resolved == (catalog.get("sts"), "/token")

    @pytest.mark.parametrize(
        ("path", "expected"),
        [
            # The handwritten client repeats the native root.
            (
                "/sqladmin/sql/v1beta4/projects/p/instances",
                "/sql/v1beta4/projects/p/instances",
            ),
            # The generated client omits the version.
            (
                "/sqladmin/projects/p/instances/i/databases",
                "/sql/v1beta4/projects/p/instances/i/databases",
            ),
            # And the plain synthetic form still works.
            ("/sqladmin/v1beta4/projects/p/instances", "/sql/v1beta4/projects/p/instances"),
        ],
    )
    def test_cloud_sql_accepts_every_shape_its_clients_send(self, path, expected):
        resolved = catalog.resolve_path(path)
        assert resolved is not None
        assert resolved == (catalog.get("sqladmin"), expected)

    @pytest.mark.parametrize(
        ("path", "expected"),
        [
            ("/storage/v1/b", "/storage/v1/b"),
            ("/bigquery/v2/projects/p/datasets", "/bigquery/v2/projects/p/datasets"),
            ("/dns/v1/projects/p/managedZones", "/dns/v1/projects/p/managedZones"),
            ("/compute/v1/projects/p/global/networks", "/compute/v1/projects/p/global/networks"),
        ],
    )
    def test_the_normalisation_leaves_well_formed_paths_alone(self, path, expected):
        resolved = catalog.resolve_path(path)
        assert resolved is not None and resolved[1] == expected

    def test_a_service_without_a_native_root_is_untouched(self):
        resolved = catalog.resolve_path("/pubsub/v1/projects/p/topics/t")
        assert resolved is not None and resolved[1] == "/v1/projects/p/topics/t"


class TestNames:
    @pytest.mark.parametrize("project_id", ["s3ns:demo-project", "demo-project"])
    def test_valid_project_ids(self, project_id):
        assert names.validate_project_id(project_id) == project_id

    @pytest.mark.parametrize("project_id", ["s3ns:demo", "x", "UPPER-CASE", "-leading"])
    def test_invalid_project_ids(self, project_id):
        with pytest.raises(InvalidArgument):
            names.validate_project_id(project_id)

    @pytest.mark.parametrize("name", ["my-bucket", "a.b-c_d", "abc"])
    def test_valid_bucket_names(self, name):
        assert names.validate_bucket_name(name) == name

    @pytest.mark.parametrize("name", ["ab", "UPPER", "has..dots", "-dash"])
    def test_invalid_bucket_names(self, name):
        with pytest.raises(InvalidArgument):
            names.validate_bucket_name(name)

    def test_parse_resource_name(self):
        assert names.parse("projects/p/topics/t", "projects", "topics") == {
            "project": "p",
            "topic": "t",
        }

    @pytest.mark.parametrize("name", ["projects/p", "projects/p/queues/q", "p/t"])
    def test_parse_rejects_a_mismatched_shape(self, name):
        with pytest.raises(InvalidArgument):
            names.parse(name, "projects", "topics")


class TestIamPolicy:
    def test_round_trips_through_the_api_shape(self):
        payload = {
            "version": 3,
            "etag": "abc",
            "bindings": [{"role": "roles/viewer", "members": ["user:a@example.com"]}],
        }
        policy = IamPolicy.from_api(payload)
        assert policy.to_api() == payload

    def test_binding_without_a_role_is_rejected(self):
        with pytest.raises(InvalidArgument):
            IamPolicy.from_api({"bindings": [{"members": ["user:a@example.com"]}]})

    def test_permission_check_expands_role_patterns(self):
        policy = IamPolicy.from_api(
            {"bindings": [{"role": "roles/storage.admin", "members": ["user:a@example.com"]}]}
        )
        assert policy.permits("user:a@example.com", "storage.buckets.create")
        assert not policy.permits("user:a@example.com", "pubsub.topics.publish")
        assert not policy.permits("user:b@example.com", "storage.buckets.create")

    def test_all_users_binding_applies_to_anyone(self):
        policy = IamPolicy.from_api(
            {"bindings": [{"role": "roles/storage.objectViewer", "members": ["allUsers"]}]}
        )
        assert policy.permits("user:anyone@example.com", "storage.objects.get")


class TestMachineCatalogue:
    """The S3NS hardware table. Availability here is what the parity rules enforce."""

    def test_only_c4_c3_m3_and_a3_exist(self):
        series = {machines.series_of(machine.name) for machine in machines.MACHINE_TYPES}
        assert series == {"c4", "c3", "m3", "a3"}

    @pytest.mark.parametrize(("series", "sizes"), [("c4", "C4_SIZES"), ("c3", "C3_SIZES")])
    def test_the_c_series_grids_are_complete(self, series, sizes):
        names = {machine.name for machine in machines.MACHINE_TYPES}
        for shape in ("standard", "highmem", "highcpu"):
            for cpus in getattr(machines, sizes):
                assert f"{series}-{shape}-{cpus}" in names

    def test_fractional_memory_is_described_exactly(self):
        machine = machines.machine_type("c4-standard-2")
        assert machine is not None
        assert machine.description == "C4 standard 2 vCPUs, 7.5 GB RAM"

    def test_no_bare_metal_or_local_ssd_shapes(self):
        names = [machine.name for machine in machines.MACHINE_TYPES]
        assert not [name for name in names if name.endswith(("-metal", "-lssd"))]

    def test_a3_high_carries_one_h100_per_gpu_in_its_name(self):
        for gpus in (1, 2, 4, 8):
            machine = machines.machine_type(f"a3-highgpu-{gpus}g-nolssd")
            assert machine is not None
            assert (machine.accelerator_type, machine.accelerator_count) == (
                "nvidia-h100-80gb",
                gpus,
            )

    @pytest.mark.parametrize(
        ("name", "cpus", "memory_mb"),
        [
            ("c3-highcpu-4", 4, 8192),
            ("c3-standard-4", 4, 16384),
            ("c3-highmem-4", 4, 32768),
            ("c3-standard-176", 176, 176 * 4 * 1024),
            ("c4-highcpu-2", 2, 4096),
            ("c4-standard-8", 8, 30720),
            ("c4-highmem-288", 288, int(288 * 7.75 * 1024)),
            ("a3-highgpu-8g-nolssd", 208, 1872 * 1024),
        ],
    )
    def test_memory_ratios_match_the_documented_shapes(self, name, cpus, memory_mb):
        machine = machines.machine_type(name)
        assert machine is not None
        assert (machine.guest_cpus, machine.memory_mb) == (cpus, memory_mb)

    def test_only_the_a3_types_carry_accelerators(self):
        with_gpus = [m.name for m in machines.MACHINE_TYPES if m.supports_accelerators]
        assert with_gpus == [
            "a3-edgegpu-8g-nolssd",
            "a3-highgpu-1g-nolssd",
            "a3-highgpu-2g-nolssd",
            "a3-highgpu-4g-nolssd",
            "a3-highgpu-8g-nolssd",
        ]

    def test_hyperdisk_balanced_is_the_only_disk_type(self):
        assert [disk.name for disk in machines.DISK_TYPES] == ["hyperdisk-balanced"]

    def test_h100_is_the_only_accelerator(self):
        assert [item.name for item in machines.ACCELERATOR_TYPES] == ["nvidia-h100-80gb"]

    def test_no_arm_image_families(self):
        assert all(
            image.architecture == machines.ARCHITECTURE_X86 for image in machines.IMAGE_FAMILIES
        )

    @pytest.mark.parametrize("name", ["t2a-standard-4", "c4a-standard-8"])
    def test_arm_families_are_recognised_as_arm(self, name):
        assert machines.is_arm(name)

    @pytest.mark.parametrize("name", ["c3-standard-4", "m3-ultramem-32", "e2-medium"])
    def test_non_arm_families_are_not(self, name):
        assert not machines.is_arm(name)

    @pytest.mark.parametrize("name", ["e2-medium", "n1-standard-1", "a3-highgpu-8g"])
    def test_unavailable_machine_types_are_absent(self, name):
        assert machines.machine_type(name) is None

    def test_lookups_return_none_for_unknown_names(self):
        assert machines.disk_type("pd-ssd") is None
        assert machines.accelerator_type("nvidia-tesla-t4") is None
        assert machines.image_family("windows-2022") is None


class TestComputeRouting:
    """Regressions from the phase-2 conformance run."""

    def test_gke_native_path_resolves_despite_the_shared_v1_projects_root(self):
        """``google-cloud-container`` posts here; only the ``locations`` segment disambiguates."""
        resolved = catalog.resolve_path("/v1/projects/s3ns:demo/locations/u-france-east1/clusters")
        assert resolved is not None and resolved[0].key == "container"

    @pytest.mark.parametrize(
        "path",
        [
            "/v1/projects/s3ns:demo/topics/t1",
            "/v1/projects/s3ns:demo/serviceAccounts",
            "/v1/projects/s3ns:demo/services",
        ],
    )
    def test_the_gke_pattern_does_not_swallow_its_neighbours(self, path):
        assert catalog.resolve_path(path) is None

    def test_compute_native_path_resolves(self):
        resolved = catalog.resolve_path("/compute/v1/projects/p/zones/u-france-east1-a/instances")
        assert resolved is not None and resolved[0].key == "compute"


class TestDoneOperation:
    def test_a_type_url_tags_the_response(self):
        operation = done_operation("operations/x", {"name": "r"}, "type.googleapis.com/T")
        assert operation == {
            "name": "operations/x",
            "done": True,
            "response": {"@type": "type.googleapis.com/T", "name": "r"},
        }

    def test_metadata_is_included_only_when_given(self):
        assert "metadata" not in done_operation("o", {})
        assert done_operation("o", {}, metadata={"verb": "create"})["metadata"] == {
            "verb": "create"
        }
