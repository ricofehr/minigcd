"""Domain layer: the S3NS universe, the catalog and resource-name rules."""

from __future__ import annotations

import pytest

from minis3ns.domain import catalog, names
from minis3ns.domain.errors import InvalidArgument
from minis3ns.domain.iam import IamPolicy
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
