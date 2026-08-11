"""Cloud SQL Admin — control plane, with the four S3NS restrictions that bite at apply time."""

from __future__ import annotations

import pytest

from minis3ns.domain import machines

from .conftest import PROJECT

BASE = f"/sqladmin/v1beta4/projects/{PROJECT}"


@pytest.fixture
def instance(client) -> str:
    response = client.post(
        f"{BASE}/instances",
        json={
            "name": "db-main",
            "region": "u-france-east1",
            "databaseVersion": "POSTGRES_16",
            "settings": {"tier": "db-perf-optimized-C-4"},
        },
    )
    assert response.status_code == 200
    return "db-main"


class TestInstances:
    def test_insert_returns_a_finished_operation(self, client, instance):
        del instance
        operations = client.get(f"{BASE}/operations").json()["items"]
        assert operations[0]["status"] == "DONE"
        assert operations[0]["operationType"] == "CREATE"
        assert operations[0]["kind"] == "sql#operation"

    def test_instance_is_runnable_with_a_connection_name(self, client, instance):
        body = client.get(f"{BASE}/instances/{instance}").json()
        assert body["state"] == "RUNNABLE"
        assert body["connectionName"] == f"demo-project:u-france-east1:{instance}"
        assert body["ipAddresses"][0]["type"] == "PRIMARY"
        assert body["serverCaCert"]["cert"].startswith("-----BEGIN CERTIFICATE-----")

    def test_settings_are_filled_in_beyond_the_request(self, client, instance):
        """A field the provider defaults but the API omits becomes permanent plan drift."""
        settings = client.get(f"{BASE}/instances/{instance}").json()["settings"]
        assert settings["edition"] == "ENTERPRISE_PLUS"
        assert settings["dataDiskType"] == "HYPERDISK_BALANCED"
        assert settings["backupConfiguration"]["location"] == "u-france-east1"
        assert settings["ipConfiguration"]["sslMode"]
        assert settings["activationPolicy"] == "ALWAYS"

    def test_read_replica_is_linked_to_its_primary(self, client, instance):
        """Dropping these two fields makes Terraform replace the replica on every plan."""
        response = client.post(
            f"{BASE}/instances",
            json={
                "name": "db-replica",
                "region": "u-france-east1",
                "databaseVersion": "POSTGRES_16",
                "masterInstanceName": instance,
                "replicaConfiguration": {"failoverTarget": False},
                "settings": {"tier": "db-perf-optimized-C-4"},
            },
        )
        assert response.status_code == 200

        replica = client.get(f"{BASE}/instances/db-replica").json()
        assert replica["masterInstanceName"] == instance
        assert replica["instanceType"] == "READ_REPLICA_INSTANCE"
        assert replica["replicaConfiguration"]["failoverTarget"] is False
        assert client.get(f"{BASE}/instances/{instance}").json()["replicaNames"] == ["db-replica"]

    def test_deleting_a_replica_clears_it_from_the_primary(self, client, instance):
        """The qualified form names the same primary, and echoes back unchanged."""
        client.post(
            f"{BASE}/instances",
            json={
                "name": "db-replica",
                "masterInstanceName": f"demo-project:{instance}",
                "settings": {"tier": "db-perf-optimized-C-4"},
            },
        )
        qualified = client.get(f"{BASE}/instances/db-replica").json()["masterInstanceName"]
        assert qualified == f"demo-project:{instance}"
        assert client.delete(f"{BASE}/instances/db-replica").status_code == 200
        assert client.get(f"{BASE}/instances/{instance}").json()["replicaNames"] == []

    def test_replica_of_an_unknown_primary_is_refused(self, client):
        response = client.post(
            f"{BASE}/instances",
            json={"name": "db-orphan", "masterInstanceName": "db-absent"},
        )
        assert response.status_code == 404

    def test_ip_address_is_stable_across_reads(self, client, instance):
        first = client.get(f"{BASE}/instances/{instance}").json()["ipAddresses"]
        assert client.get(f"{BASE}/instances/{instance}").json()["ipAddresses"] == first

    def test_list_and_duplicate(self, client, instance):
        assert len(client.get(f"{BASE}/instances").json()["items"]) == 1
        response = client.post(f"{BASE}/instances", json={"name": instance})
        assert response.status_code == 409

    def test_patch_bumps_the_settings_version(self, client, instance):
        before = client.get(f"{BASE}/instances/{instance}").json()["settings"]["settingsVersion"]
        client.patch(f"{BASE}/instances/{instance}", json={"settings": {"dataDiskSizeGb": 200}})
        after = client.get(f"{BASE}/instances/{instance}").json()["settings"]
        assert after["dataDiskSizeGb"] == "200"
        assert int(after["settingsVersion"]) == int(before) + 1

    def test_deletion_protection_blocks_delete(self, client, instance):
        client.patch(
            f"{BASE}/instances/{instance}",
            json={"settings": {"deletionProtectionEnabled": True}},
        )
        response = client.delete(f"{BASE}/instances/{instance}")
        assert response.status_code == 400
        assert "deletion protection" in response.json()["error"]["message"]

    def test_delete_removes_children(self, client, instance):
        client.post(f"{BASE}/instances/{instance}/databases", json={"name": "appdb"})
        assert client.delete(f"{BASE}/instances/{instance}").status_code == 200
        assert client.get(f"{BASE}/instances/{instance}").status_code == 404
        assert client.get(f"{BASE}/instances/{instance}/databases").status_code == 404

    def test_name_is_required(self, client):
        assert client.post(f"{BASE}/instances", json={}).status_code == 400


class TestDatabasesAndUsers:
    def test_database_defaults_follow_the_engine(self, client, instance):
        client.post(f"{BASE}/instances/{instance}/databases", json={"name": "appdb"})
        database = client.get(f"{BASE}/instances/{instance}/databases/appdb").json()
        assert database["charset"] == "UTF8"
        assert database["collation"] == "en_US.UTF8"

    def test_mysql_database_defaults_differ(self, client):
        client.post(f"{BASE}/instances", json={"name": "db-mysql", "databaseVersion": "MYSQL_8_0"})
        client.post(f"{BASE}/instances/db-mysql/databases", json={"name": "appdb"})
        database = client.get(f"{BASE}/instances/db-mysql/databases/appdb").json()
        assert database["charset"] == "utf8"

    def test_duplicate_database_is_rejected(self, client, instance):
        client.post(f"{BASE}/instances/{instance}/databases", json={"name": "appdb"})
        response = client.post(f"{BASE}/instances/{instance}/databases", json={"name": "appdb"})
        assert response.status_code == 409

    def test_user_lifecycle(self, client, instance):
        client.post(f"{BASE}/instances/{instance}/users", json={"name": "app", "password": "x"})
        assert len(client.get(f"{BASE}/instances/{instance}/users").json()["items"]) == 1
        assert client.delete(f"{BASE}/instances/{instance}/users?name=app").status_code == 200
        assert client.get(f"{BASE}/instances/{instance}/users").json()["items"] == []

    def test_deleting_an_absent_user_is_not_found(self, client, instance):
        assert client.delete(f"{BASE}/instances/{instance}/users?name=ghost").status_code == 404

    def test_backup_run_lifecycle(self, client, instance):
        assert client.post(f"{BASE}/instances/{instance}/backupRuns", json={}).status_code == 200
        runs = client.get(f"{BASE}/instances/{instance}/backupRuns").json()["items"]
        assert runs[0]["status"] == "SUCCESSFUL"
        assert runs[0]["location"] == "u-france-east1"


class TestCatalogue:
    def test_tiers_lists_only_the_c3_shapes(self, client):
        tiers = {entry["tier"] for entry in client.get(f"{BASE}/tiers").json()["items"]}
        assert tiers == set(machines.SQL_TIERS)

    def test_flags_are_listed(self, client):
        names = {flag["name"] for flag in client.get("/sqladmin/v1beta4/flags").json()["items"]}
        assert "max_connections" in names


class TestS3nsRestrictions:
    def test_sql_server_is_not_offered(self, client):
        response = client.post(
            f"{BASE}/instances",
            json={"name": "db-ms", "databaseVersion": "SQLSERVER_2019_STANDARD"},
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "sql-engine"

    def test_enterprise_edition_is_not_offered(self, client):
        response = client.post(
            f"{BASE}/instances", json={"name": "db-e", "settings": {"edition": "ENTERPRISE"}}
        )
        assert response.json()["error"]["details"][0]["rule"] == "sql-edition"

    def test_a_google_cloud_tier_is_refused(self, client):
        response = client.post(
            f"{BASE}/instances", json={"name": "db-t", "settings": {"tier": "db-n1-standard-1"}}
        )
        assert response.json()["error"]["details"][0]["rule"] == "sql-tier"
        assert "db-perf-optimized-C-4" in response.json()["error"]["message"]

    @pytest.mark.parametrize("disk", ["PD_SSD", "PD_HDD"])
    def test_persistent_disk_does_not_exist(self, client, disk):
        response = client.post(
            f"{BASE}/instances", json={"name": "db-d", "settings": {"dataDiskType": disk}}
        )
        assert response.json()["error"]["details"][0]["rule"] == "sql-storage"

    def test_data_cache_is_not_available(self, client):
        response = client.post(
            f"{BASE}/instances",
            json={"name": "db-c", "settings": {"dataCacheConfig": {"dataCacheEnabled": True}}},
        )
        assert response.json()["error"]["details"][0]["rule"] == "sql-data-cache"

    def test_private_services_access_is_not_available(self, client):
        """The configuration every Google Cloud tutorial writes for a private IP. It is
        accepted by the API surface right up to the peering that does not exist here."""
        response = client.post(
            f"{BASE}/instances",
            json={
                "name": "db-psa",
                "settings": {
                    "ipConfiguration": {
                        "ipv4Enabled": False,
                        "privateNetwork": f"projects/{PROJECT}/global/networks/vpc-main",
                    }
                },
            },
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "sql-networking"
        assert "Private Service Connect" in response.json()["error"]["message"]

    def test_private_services_access_is_refused_on_patch_too(self, client, instance):
        """The rule lives in the settings builder, which both write routes go through."""
        response = client.patch(
            f"{BASE}/instances/{instance}",
            json={"settings": {"ipConfiguration": {"privateNetwork": "vpc-main"}}},
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "sql-networking"

    def test_private_services_access_only_warns_in_warn_mode(self, lenient_client):
        """`warn` asks for a permissive GCP emulator, so the field round-trips untouched."""
        response = lenient_client.post(
            f"{BASE}/instances",
            json={
                "name": "db-warn",
                "settings": {
                    "ipConfiguration": {"ipv4Enabled": False, "privateNetwork": "vpc-main"}
                },
            },
        )
        assert response.status_code == 200
        body = lenient_client.get(f"{BASE}/instances/db-warn").json()
        assert body["settings"]["ipConfiguration"]["privateNetwork"] == "vpc-main"

    def test_an_allocated_ip_range_is_not_available(self, client):
        """The range exists to be peered, and there is no peering here."""
        response = client.post(
            f"{BASE}/instances",
            json={
                "name": "db-range",
                "settings": {"ipConfiguration": {"allocatedIpRange": "google-managed-services"}},
            },
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "sql-networking"

    def test_private_path_for_google_services_is_not_available(self, client):
        response = client.post(
            f"{BASE}/instances",
            json={
                "name": "db-pp",
                "settings": {"ipConfiguration": {"enablePrivatePathForGoogleCloudServices": True}},
            },
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "sql-networking"

    def test_psc_service_automation_is_not_available(self, client):
        response = client.post(
            f"{BASE}/instances",
            json={
                "name": "db-auto",
                "settings": {
                    "ipConfiguration": {
                        "ipv4Enabled": False,
                        "pscConfig": {
                            "pscEnabled": True,
                            "pscAutoConnections": [{"consumerNetwork": "vpc-main"}],
                        },
                    }
                },
            },
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "sql-networking"

    def test_psc_with_a_public_ip_is_refused(self, client):
        """Where the fix for privateNetwork goes wrong: drop it, add pscConfig, and the
        instance keeps the public IP ipv4Enabled defaults to — private-looking, world-facing."""
        response = client.post(
            f"{BASE}/instances",
            json={
                "name": "db-both",
                "settings": {"ipConfiguration": {"pscConfig": {"pscEnabled": True}}},
            },
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "sql-networking"
        assert "ipv4Enabled" in response.json()["error"]["message"]

    def test_private_service_connect_is_the_supported_way(self, client):
        response = client.post(
            f"{BASE}/instances",
            json={
                "name": "db-psc",
                "settings": {
                    "ipConfiguration": {
                        "ipv4Enabled": False,
                        "pscConfig": {
                            "pscEnabled": True,
                            "allowedConsumerProjects": [PROJECT],
                        },
                    }
                },
            },
        )
        assert response.status_code == 200

        body = client.get(f"{BASE}/instances/db-psc").json()
        assert body["settings"]["ipConfiguration"]["pscConfig"]["pscEnabled"] is True
        assert body["pscServiceAttachmentLink"].endswith("/serviceAttachments/db-psc-psc")
        # No public IP either, so the instance has no addresses at all.
        assert body["ipAddresses"] == []

    @pytest.mark.parametrize("user_type", ["CLOUD_IAM_USER", "CLOUD_IAM_GROUP"])
    def test_iam_auth_is_limited_to_service_accounts(self, client, instance, user_type):
        response = client.post(
            f"{BASE}/instances/{instance}/users", json={"name": "me@example.fr", "type": user_type}
        )
        assert response.json()["error"]["details"][0]["rule"] == "sql-iam-auth"

    def test_a_service_account_iam_user_is_allowed(self, client, instance):
        response = client.post(
            f"{BASE}/instances/{instance}/users",
            json={"name": "sa@p.s3ns.iam.gserviceaccount.com", "type": "CLOUD_IAM_SERVICE_ACCOUNT"},
        )
        assert response.status_code == 200

    def test_a_google_cloud_region_is_refused(self, client):
        response = client.post(f"{BASE}/instances", json={"name": "db-r", "region": "europe-west1"})
        assert response.json()["error"]["details"][0]["rule"] == "single-region"

    def test_regional_availability_is_allowed(self, client):
        """Multi-zone HA exists here; only multi-*region* does not."""
        response = client.post(
            f"{BASE}/instances",
            json={"name": "db-ha", "settings": {"availabilityType": "REGIONAL"}},
        )
        assert response.status_code == 200
