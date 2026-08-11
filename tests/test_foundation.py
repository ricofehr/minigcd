"""Resource Manager, IAM, STS, Service Usage and API Keys."""

from __future__ import annotations

import base64
import json

from .conftest import PROJECT

PROJECTS = "/cloudresourcemanager/v3/projects"
SERVICE_ACCOUNTS = f"/iam/v1/projects/{PROJECT}/serviceAccounts"


class TestResourceManager:
    def test_create_returns_a_completed_operation(self, client):
        body = client.post(PROJECTS, json={"projectId": PROJECT}).json()
        assert body["done"] is True
        assert body["response"]["projectId"] == PROJECT
        assert body["response"]["state"] == "ACTIVE"

    def test_project_number_is_stable(self, client):
        first = client.post(PROJECTS, json={"projectId": PROJECT}).json()["response"]
        client.post("/_minis3ns/reset")
        second = client.post(PROJECTS, json={"projectId": PROJECT}).json()["response"]
        assert first["projectNumber"] == second["projectNumber"]

    def test_display_name_defaults_to_the_bare_id(self, client):
        body = client.post(PROJECTS, json={"projectId": PROJECT}).json()["response"]
        assert body["displayName"] == "demo-project"

    def test_project_id_is_required(self, client):
        assert client.post(PROJECTS, json={}).status_code == 400

    def test_duplicate_conflicts(self, client):
        client.post(PROJECTS, json={"projectId": PROJECT})
        assert client.post(PROJECTS, json={"projectId": PROJECT}).status_code == 409

    def test_get_and_list(self, client):
        client.post(PROJECTS, json={"projectId": PROJECT})
        assert client.get(f"{PROJECTS}/{PROJECT}").json()["projectId"] == PROJECT
        listed = client.get(PROJECTS).json()["projects"]
        assert [item["projectId"] for item in listed] == [PROJECT]

    def test_get_unknown(self, client):
        assert client.get(f"{PROJECTS}/s3ns:absent-project").status_code == 404

    def test_patch_labels(self, client):
        client.post(PROJECTS, json={"projectId": PROJECT})
        body = client.patch(f"{PROJECTS}/{PROJECT}", json={"labels": {"team": "devops"}}).json()
        assert body["response"]["labels"] == {"team": "devops"}

    def test_delete_marks_the_project(self, client):
        client.post(PROJECTS, json={"projectId": PROJECT})
        body = client.delete(f"{PROJECTS}/{PROJECT}").json()
        assert body["response"]["state"] == "DELETE_REQUESTED"

    def test_creating_a_project_enables_the_default_apis(self, client):
        client.post(PROJECTS, json={"projectId": PROJECT})
        services = client.get(f"/serviceusage/v1/projects/{PROJECT}/services").json()["services"]
        enabled = {service["config"]["name"] for service in services}
        assert "cloudresourcemanager.s3nsapis.fr" in enabled
        assert "iam.s3nsapis.fr" in enabled

    def test_iam_policy_round_trip(self, client):
        client.post(PROJECTS, json={"projectId": PROJECT})
        policy = {"bindings": [{"role": "roles/viewer", "members": ["user:a@example.com"]}]}
        client.post(f"{PROJECTS}/{PROJECT}:setIamPolicy", json={"policy": policy})
        stored = client.post(f"{PROJECTS}/{PROJECT}:getIamPolicy", json={}).json()
        assert stored["bindings"] == policy["bindings"]

    def test_v1_iam_policy_shares_the_v3_store(self, client):
        """`google_project_iam_member` is handwritten and only speaks v1, so v1 has to work."""
        client.post(PROJECTS, json={"projectId": PROJECT})
        policy = {"bindings": [{"role": "roles/logging.logWriter", "members": ["user:a@e.fr"]}]}
        set_response = client.post(
            f"/cloudresourcemanager/v1/projects/{PROJECT}:setIamPolicy", json={"policy": policy}
        )
        assert set_response.status_code == 200

        for version in ("v1", "v3"):
            stored = client.post(
                f"/cloudresourcemanager/{version}/projects/{PROJECT}:getIamPolicy", json={}
            ).json()
            assert stored["bindings"] == policy["bindings"]

    def test_test_iam_permissions_echoes_the_request(self, client):
        response = client.post(
            f"{PROJECTS}/{PROJECT}:testIamPermissions",
            json={"permissions": ["storage.buckets.create"]},
        )
        assert response.json()["permissions"] == ["storage.buckets.create"]

    def test_folders(self, client):
        created = client.post(
            "/cloudresourcemanager/v3/folders", json={"displayName": "eng"}
        ).json()
        folder_id = created["response"]["name"].split("/")[-1]
        assert (
            client.get(f"/cloudresourcemanager/v3/folders/{folder_id}").json()["displayName"]
            == "eng"
        )
        assert client.get("/cloudresourcemanager/v3/folders").json()["folders"]
        assert client.delete(f"/cloudresourcemanager/v3/folders/{folder_id}").status_code == 200

    def test_legacy_v1_project_read(self, client):
        client.post(PROJECTS, json={"projectId": PROJECT})
        body = client.get(f"/cloudresourcemanager/v1/projects/{PROJECT}").json()
        assert body["lifecycleState"] == "ACTIVE"
        assert body["projectId"] == PROJECT

    def test_v1_project_lifecycle(self, client):
        """Terraform's ``google_project`` is a handwritten resource that still calls v1."""
        created = client.post(
            "/cloudresourcemanager/v1/projects",
            json={"projectId": PROJECT, "name": "demo"},
        ).json()
        assert created["done"] is True
        assert created["response"]["@type"].endswith("cloudresourcemanager.v1.Project")
        assert created["response"]["lifecycleState"] == "ACTIVE"
        # v1 spells the display name 'name'; dropping it left the caller reading back a name
        # it never set.
        assert created["response"]["name"] == "demo"

        renamed = client.put(
            f"/cloudresourcemanager/v1/projects/{PROJECT}", json={"name": "renamed"}
        )
        assert renamed.json()["name"] == "renamed"
        assert client.delete(f"/cloudresourcemanager/v1/projects/{PROJECT}").status_code == 200

    def test_v1_parent_round_trips_through_the_v3_shape(self, client):
        """v1 sends ``{"type": "folder", "id": "1"}`` where v3 stores ``folders/1``."""
        client.post(
            "/cloudresourcemanager/v1/projects",
            json={"projectId": PROJECT, "parent": {"type": "folder", "id": "1"}},
        )
        assert (
            client.get(f"/cloudresourcemanager/v3/projects/{PROJECT}").json()["parent"]
            == "folders/1"
        )
        assert client.get(f"/cloudresourcemanager/v1/projects/{PROJECT}").json()["parent"] == {
            "type": "folder",
            "id": "1",
        }

    def test_a_non_string_parent_does_not_break_the_v1_read(self, client):
        """A v3 caller can store anything; a TypeError here would 500 every later v1 read."""
        client.post(PROJECTS, json={"projectId": PROJECT, "parent": 5})
        response = client.get(f"/cloudresourcemanager/v1/projects/{PROJECT}")
        assert response.status_code == 200
        assert response.json()["parent"] == {}

    def test_v1_operation_poll_finds_its_project(self, client):
        """The provider polls the operation by name; it has to resolve back to the project."""
        operation = client.post(
            "/cloudresourcemanager/v1/projects", json={"projectId": PROJECT}
        ).json()["name"]
        polled = client.get(f"/cloudresourcemanager/v1/{operation}")
        assert polled.status_code == 200
        assert polled.json()["done"] is True
        assert polled.json()["response"]["projectId"] == PROJECT

    def test_v1_create_enables_only_the_default_services(self, client):
        """Same rule as v3: an explicitly created project is not fully bootstrapped."""
        client.post("/cloudresourcemanager/v1/projects", json={"projectId": PROJECT})
        enabled = client.get(f"/serviceusage/v1/projects/{PROJECT}/services").json()
        names = {entry["config"]["name"] for entry in enabled["services"]}
        assert "iam.s3nsapis.fr" in names
        assert "cloudkms.s3nsapis.fr" not in names


class TestIam:
    def test_service_account_email_uses_the_s3ns_domain(self, client):
        body = client.post(SERVICE_ACCOUNTS, json={"accountId": "deployer"}).json()
        assert body["email"] == "deployer@demo-project.s3ns.iam.gserviceaccount.com"
        assert body["disabled"] is False

    def test_account_id_is_required(self, client):
        assert client.post(SERVICE_ACCOUNTS, json={}).status_code == 400

    def test_duplicate_conflicts(self, client):
        client.post(SERVICE_ACCOUNTS, json={"accountId": "deployer"})
        assert client.post(SERVICE_ACCOUNTS, json={"accountId": "deployer"}).status_code == 409

    def test_get_list_patch_delete(self, client):
        email = client.post(SERVICE_ACCOUNTS, json={"accountId": "deployer"}).json()["email"]
        assert client.get(f"{SERVICE_ACCOUNTS}/{email}").json()["email"] == email
        assert len(client.get(SERVICE_ACCOUNTS).json()["accounts"]) == 1

        patched = client.patch(
            f"{SERVICE_ACCOUNTS}/{email}", json={"serviceAccount": {"displayName": "Deployer"}}
        ).json()
        assert patched["displayName"] == "Deployer"

        assert client.delete(f"{SERVICE_ACCOUNTS}/{email}").status_code == 200
        assert client.get(f"{SERVICE_ACCOUNTS}/{email}").status_code == 404

    def test_disable_and_enable(self, client):
        email = client.post(SERVICE_ACCOUNTS, json={"accountId": "deployer"}).json()["email"]
        client.post(f"{SERVICE_ACCOUNTS}/{email}:disable")
        assert client.get(f"{SERVICE_ACCOUNTS}/{email}").json()["disabled"] is True
        client.post(f"{SERVICE_ACCOUNTS}/{email}:enable")
        assert client.get(f"{SERVICE_ACCOUNTS}/{email}").json()["disabled"] is False

    def test_key_material_carries_the_s3ns_universe_domain(self, client):
        email = client.post(SERVICE_ACCOUNTS, json={"accountId": "deployer"}).json()["email"]
        key = client.post(f"{SERVICE_ACCOUNTS}/{email}/keys").json()
        material = json.loads(base64.b64decode(key["privateKeyData"]))
        assert material["universe_domain"] == "s3nsapis.fr"
        assert material["token_uri"] == "https://sts.s3nsapis.fr/v1/token"
        assert material["client_email"] == email

    def test_listing_keys_hides_the_private_material(self, client):
        email = client.post(SERVICE_ACCOUNTS, json={"accountId": "deployer"}).json()["email"]
        client.post(f"{SERVICE_ACCOUNTS}/{email}/keys")
        keys = client.get(f"{SERVICE_ACCOUNTS}/{email}/keys").json()["keys"]
        assert len(keys) == 1
        assert "privateKeyData" not in keys[0]

    def test_delete_key(self, client):
        email = client.post(SERVICE_ACCOUNTS, json={"accountId": "deployer"}).json()["email"]
        key_id = client.post(f"{SERVICE_ACCOUNTS}/{email}/keys").json()["name"].split("/")[-1]
        assert client.delete(f"{SERVICE_ACCOUNTS}/{email}/keys/{key_id}").status_code == 200
        assert client.delete(f"{SERVICE_ACCOUNTS}/{email}/keys/{key_id}").status_code == 404

    def test_custom_roles(self, client):
        created = client.post(
            f"/iam/v1/projects/{PROJECT}/roles",
            json={
                "roleId": "bucketReader",
                "role": {"title": "Bucket reader", "includedPermissions": ["storage.objects.get"]},
            },
        ).json()
        assert created["name"] == f"projects/{PROJECT}/roles/bucketReader"
        assert client.get(f"/iam/v1/projects/{PROJECT}/roles").json()["roles"]
        assert (
            client.get(f"/iam/v1/projects/{PROJECT}/roles/bucketReader").json()["title"]
            == "Bucket reader"
        )
        assert client.delete(f"/iam/v1/projects/{PROJECT}/roles/bucketReader").json()["deleted"]

    def test_role_id_is_required(self, client):
        assert client.post(f"/iam/v1/projects/{PROJECT}/roles", json={}).status_code == 400

    def test_generate_access_token(self, client):
        email = client.post(SERVICE_ACCOUNTS, json={"accountId": "deployer"}).json()["email"]
        body = client.post(
            f"/iamcredentials/v1/projects/-/serviceAccounts/{email}:generateAccessToken",
            json={"scope": ["https://www.googleapis.com/auth/cloud-platform"]},
        ).json()
        assert body["accessToken"].startswith("minis3ns.")

    def test_generate_access_token_for_an_unknown_account(self, client):
        response = client.post(
            "/iamcredentials/v1/projects/-/serviceAccounts/absent@x.s3ns.iam.gserviceaccount.com"
            ":generateAccessToken",
            json={"scope": []},
        )
        assert response.status_code == 404


class TestSts:
    def test_token_exchange(self, client):
        body = client.post(
            "/sts/v1/token",
            json={
                "grantType": "urn:ietf:params:oauth:grant-type:token-exchange",
                "audience": "locations/global/workforcePools/pool/providers/idp",
                "subjectToken": "external",
            },
        ).json()
        assert body["token_type"] == "Bearer"
        assert body["access_token"].startswith("minis3ns.sts.")
        assert body["expires_in"] == 3600

    def test_unsupported_grant_type(self, client):
        response = client.post("/sts/v1/token", json={"grantType": "password"})
        assert response.status_code == 400

    def test_form_encoded_exchange(self, client):
        response = client.post(
            "/sts/v1/token",
            data={
                "grant_type": "urn:ietf:params:oauth:grant-type:token-exchange",
                "audience": "aud",
            },
        )
        assert response.status_code == 200

    def test_introspect(self, client):
        token = client.post(
            "/sts/v1/token",
            json={"grantType": "urn:ietf:params:oauth:grant-type:token-exchange"},
        ).json()["access_token"]
        assert client.post("/sts/v1/introspect", json={"token": token}).json()["active"] is True
        assert client.post("/sts/v1/introspect", json={"token": "other"}).json()["active"] is False


class TestServiceUsage:
    def test_enable_then_get(self, client):
        client.post(f"/serviceusage/v1/projects/{PROJECT}/services/storage.s3nsapis.fr:enable")
        body = client.get(
            f"/serviceusage/v1/projects/{PROJECT}/services/storage.s3nsapis.fr"
        ).json()
        assert body["state"] == "ENABLED"
        assert body["config"]["title"] == "Cloud Storage"

    def test_unknown_service_reads_as_disabled(self, client):
        body = client.get(
            f"/serviceusage/v1/projects/{PROJECT}/services/bigquery.s3nsapis.fr"
        ).json()
        assert body["state"] == "DISABLED"

    def test_disable(self, client):
        client.post(f"/serviceusage/v1/projects/{PROJECT}/services/storage.s3nsapis.fr:enable")
        client.post(f"/serviceusage/v1/projects/{PROJECT}/services/storage.s3nsapis.fr:disable")
        body = client.get(
            f"/serviceusage/v1/projects/{PROJECT}/services/storage.s3nsapis.fr"
        ).json()
        assert body["state"] == "DISABLED"

    def test_batch_enable(self, client):
        response = client.post(
            f"/serviceusage/v1/projects/{PROJECT}/services:batchEnable",
            json={"serviceIds": ["storage.s3nsapis.fr", "bigquery.s3nsapis.fr"]},
        )
        assert response.status_code == 200
        assert len(response.json()["response"]["services"]) == 2

    def test_batch_enable_requires_service_ids(self, client):
        response = client.post(
            f"/serviceusage/v1/projects/{PROJECT}/services:batchEnable", json={"serviceIds": []}
        )
        assert response.status_code == 400

    def test_disabled_filter_lists_the_rest_of_the_catalog(self, client):
        """The project is created explicitly, so only the default APIs start enabled.

        A project the emulator auto-creates has everything enabled, which would leave this
        filter with nothing to report.
        """
        project = "s3ns:explicit-project"
        client.post("/cloudresourcemanager/v3/projects", json={"projectId": project})
        client.post(f"/serviceusage/v1/projects/{project}/services/storage.s3nsapis.fr:enable")
        body = client.get(f"/serviceusage/v1/projects/{project}/services?filter=state:DISABLED")
        names = {service["config"]["name"] for service in body.json()["services"]}
        assert "storage.s3nsapis.fr" not in names
        assert "cloudkms.s3nsapis.fr" in names


class TestApiKeys:
    def test_create_get_and_key_string(self, client):
        parent = f"/apikeys/v2/projects/{PROJECT}/locations/global/keys"
        created = client.post(parent, json={"keyId": "web", "displayName": "Web key"}).json()
        assert created["done"] is True

        body = client.get(f"{parent}/web").json()
        assert body["displayName"] == "Web key"
        assert client.get(f"{parent}/web/keyString").json()["keyString"].startswith("MINIS3NS-")

    def test_list_update_delete(self, client):
        parent = f"/apikeys/v2/projects/{PROJECT}/locations/global/keys"
        client.post(parent, json={"keyId": "web"})
        assert len(client.get(parent).json()["keys"]) == 1

        updated = client.patch(f"{parent}/web", json={"displayName": "Renamed"}).json()
        assert updated["response"]["displayName"] == "Renamed"

        assert client.delete(f"{parent}/web").json()["response"]["deleteTime"]
        assert client.get(f"{parent}/web").status_code == 404
