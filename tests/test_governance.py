"""Service Directory, Organization Policy, VPC Service Controls and Access Transparency.

Grouped because each is a small API and the interesting behaviour is shared: resource-name
discipline, and the narrowings Cloud de Confiance applies to VPC-SC.
"""

from __future__ import annotations

import pytest

from .conftest import PROJECT

LOCATION = "u-france-east1"
SD = f"/servicedirectory/v1/projects/{PROJECT}/locations/{LOCATION}"
OP = f"/orgpolicy/v2/projects/{PROJECT}"
ACM = "/accesscontextmanager/v1"
AA = f"/accessapproval/v1/projects/{PROJECT}"


class TestServiceDirectory:
    @pytest.fixture
    def namespace(self, client) -> str:
        response = client.post(
            f"{SD}/namespaces?namespaceId=prod", json={"labels": {"env": "prod"}}
        )
        assert response.status_code == 200
        return f"{SD}/namespaces/prod"

    def test_namespace_service_and_endpoint(self, client, namespace):
        client.post(f"{namespace}/services?serviceId=api", json={"annotations": {"team": "core"}})
        client.post(
            f"{namespace}/services/api/endpoints?endpointId=e1",
            json={"address": "10.0.0.5", "port": 8080, "network": "vpc-main"},
        )
        assert len(client.get(f"{namespace}/services").json()["services"]) == 1
        assert len(client.get(f"{namespace}/services/api/endpoints").json()["endpoints"]) == 1

    def test_resolve_inlines_the_endpoints(self, client, namespace):
        client.post(f"{namespace}/services?serviceId=api", json={})
        client.post(
            f"{namespace}/services/api/endpoints?endpointId=e1",
            json={"address": "10.0.0.5", "port": 8080},
        )
        resolved = client.post(f"{namespace}/services/api:resolve", json={}).json()
        assert resolved["service"]["endpoints"][0]["address"] == "10.0.0.5"

    def test_resolve_honours_max_endpoints(self, client, namespace):
        client.post(f"{namespace}/services?serviceId=api", json={})
        for index in range(3):
            client.post(
                f"{namespace}/services/api/endpoints?endpointId=e{index}",
                json={"address": f"10.0.0.{index}", "port": 8080},
            )
        resolved = client.post(f"{namespace}/services/api:resolve", json={"maxEndpoints": 2}).json()
        assert len(resolved["service"]["endpoints"]) == 2

    def test_deleting_a_namespace_removes_its_services(self, client, namespace):
        client.post(f"{namespace}/services?serviceId=api", json={})
        assert client.delete(namespace).status_code == 200
        client.post(f"{SD}/namespaces?namespaceId=prod", json={})
        assert client.get(f"{namespace}/services").json()["services"] == []

    def test_an_out_of_range_port_is_rejected(self, client, namespace):
        client.post(f"{namespace}/services?serviceId=api", json={})
        response = client.post(
            f"{namespace}/services/api/endpoints?endpointId=e1", json={"port": 99999}
        )
        assert response.status_code == 400

    def test_an_endpoint_on_an_absent_service_is_not_found(self, client, namespace):
        del namespace
        response = client.post(
            f"{SD}/namespaces/prod/services/ghost/endpoints?endpointId=e1", json={}
        )
        assert response.status_code == 404

    def test_patch_and_iam(self, client, namespace):
        assert client.patch(namespace, json={"labels": {"env": "qa"}}).json()["labels"] == {
            "env": "qa"
        }
        policy = {
            "policy": {"bindings": [{"role": "roles/servicedirectory.viewer", "members": []}]}
        }
        assert client.post(f"{namespace}:setIamPolicy", json=policy).status_code == 200


class TestOrgPolicy:
    CONSTRAINT = "constraints/compute.requireShieldedVm"

    @pytest.fixture
    def policy(self, client) -> str:
        response = client.post(
            f"{OP}/policies",
            json={
                "name": f"projects/{PROJECT}/policies/{self.CONSTRAINT}",
                "spec": {"rules": [{"enforce": True}]},
            },
        )
        assert response.status_code == 200
        return f"{OP}/policies/{self.CONSTRAINT}"

    def test_create_get_and_list(self, client, policy):
        assert client.get(policy).json()["spec"]["rules"] == [{"enforce": True}]
        assert len(client.get(f"{OP}/policies").json()["policies"]) == 1

    def test_constraints_include_the_built_ins(self, client):
        names = {entry["name"] for entry in client.get(f"{OP}/constraints").json()["constraints"]}
        assert self.CONSTRAINT in names
        assert "constraints/gcp.resourceLocations" in names

    def test_effective_policy_resolves_the_rules(self, client, policy):
        effective = client.get(f"{policy}:getEffectivePolicy").json()
        assert effective["spec"]["rules"] == [{"enforce": True}]

    def test_effective_policy_of_an_unset_constraint_is_empty(self, client):
        effective = client.get(
            f"{OP}/policies/constraints/iam.disableServiceAccountKeyCreation:getEffectivePolicy"
        ).json()
        assert effective["spec"]["rules"] == []

    def test_patch_and_delete(self, client, policy):
        patched = client.patch(policy, json={"spec": {"rules": [{"enforce": False}]}})
        assert patched.json()["spec"]["rules"] == [{"enforce": False}]
        assert client.delete(policy).status_code == 200
        assert client.get(policy).status_code == 404

    def test_a_policy_name_must_match_its_parent(self, client):
        response = client.post(
            f"{OP}/policies", json={"name": "projects/other/policies/constraints/x"}
        )
        assert response.status_code == 400
        assert "does not belong to parent" in response.json()["error"]["message"]

    def test_an_invalid_parent_collection_is_rejected(self, client):
        response = client.get("/orgpolicy/v2/billingAccounts/1/policies")
        assert response.status_code == 400
        assert "expected one of" in response.json()["error"]["message"]

    def test_custom_constraints_need_an_organization(self, client):
        response = client.post(
            f"{OP}/customConstraints",
            json={"name": f"projects/{PROJECT}/customConstraints/custom.x"},
        )
        assert response.status_code == 400
        assert "organization" in response.json()["error"]["message"]

    def test_custom_constraint_on_an_organization(self, client):
        name = "organizations/123/customConstraints/custom.noPublicBuckets"
        response = client.post(
            "/orgpolicy/v2/organizations/123/customConstraints",
            json={"name": name, "resourceTypes": ["storage.googleapis.com/Bucket"]},
        )
        assert response.status_code == 200
        assert client.get(f"/orgpolicy/v2/{name}").json()["name"] == name


class TestAccessContextManager:
    @pytest.fixture
    def access_policy(self, client) -> str:
        response = client.post(
            f"{ACM}/accessPolicies", json={"parent": "organizations/123", "title": "corp"}
        )
        assert response.json()["done"] is True
        return response.json()["response"]["name"]

    def test_policy_level_and_perimeter(self, client, access_policy):
        client.post(
            f"{ACM}/{access_policy}/accessLevels",
            json={
                "name": f"{access_policy}/accessLevels/trusted",
                "title": "trusted",
                "basic": {"conditions": [{"ipSubnetworks": ["10.0.0.0/8"]}]},
            },
        )
        client.post(
            f"{ACM}/{access_policy}/servicePerimeters",
            json={
                "name": f"{access_policy}/servicePerimeters/p1",
                "title": "p1",
                "status": {
                    "resources": [f"projects/{PROJECT}"],
                    "restrictedServices": ["storage.s3nsapis.fr"],
                },
            },
        )
        assert len(client.get(f"{ACM}/{access_policy}/accessLevels").json()["accessLevels"]) == 1
        perimeters = client.get(f"{ACM}/{access_policy}/servicePerimeters").json()
        assert perimeters["servicePerimeters"][0]["perimeterType"] == "PERIMETER_TYPE_REGULAR"

    def test_policies_are_filtered_by_parent(self, client, access_policy):
        del access_policy
        assert (
            len(
                client.get(f"{ACM}/accessPolicies?parent=organizations/123").json()[
                    "accessPolicies"
                ]
            )
            == 1
        )
        assert client.get(f"{ACM}/accessPolicies?parent=organizations/999").json() == {
            "accessPolicies": []
        }

    def test_a_policy_needs_an_organization_parent(self, client):
        response = client.post(f"{ACM}/accessPolicies", json={"parent": f"projects/{PROJECT}"})
        assert response.status_code == 400

    def test_a_child_name_must_match_its_policy(self, client, access_policy):
        response = client.post(
            f"{ACM}/{access_policy}/accessLevels",
            json={"name": "accessPolicies/999/accessLevels/x"},
        )
        assert response.status_code == 400

    def test_delete_cascades_to_levels_and_perimeters(self, client, access_policy):
        client.post(
            f"{ACM}/{access_policy}/accessLevels",
            json={"name": f"{access_policy}/accessLevels/trusted"},
        )
        assert client.delete(f"{ACM}/{access_policy}").json()["done"] is True
        assert client.get(f"{ACM}/{access_policy}/accessLevels/trusted").status_code == 404


class TestVpcServiceControlsRestrictions:
    @pytest.fixture
    def access_policy(self, client) -> str:
        response = client.post(f"{ACM}/accessPolicies", json={"parent": "organizations/123"})
        return response.json()["response"]["name"]

    def test_custom_access_levels_are_not_available(self, client, access_policy):
        response = client.post(
            f"{ACM}/{access_policy}/accessLevels",
            json={
                "name": f"{access_policy}/accessLevels/c1",
                "custom": {"expr": {"expression": "true"}},
            },
        )
        assert response.json()["error"]["details"][0]["rule"] == "vpc-sc-access-level"

    def test_perimeter_bridges_are_not_available(self, client, access_policy):
        response = client.post(
            f"{ACM}/{access_policy}/servicePerimeters",
            json={
                "name": f"{access_policy}/servicePerimeters/b1",
                "perimeterType": "PERIMETER_TYPE_BRIDGE",
            },
        )
        assert response.json()["error"]["details"][0]["rule"] == "vpc-sc-bridge"
        assert "ingress and egress rules" in response.json()["error"]["message"]

    def test_only_the_supported_services_can_be_restricted(self, client, access_policy):
        response = client.post(
            f"{ACM}/{access_policy}/servicePerimeters",
            json={
                "name": f"{access_policy}/servicePerimeters/p1",
                "status": {"restrictedServices": ["run.s3nsapis.fr"]},
            },
        )
        assert response.json()["error"]["details"][0]["rule"] == "vpc-sc-service"

    def test_method_selectors_cannot_be_named(self, client, access_policy):
        response = client.post(
            f"{ACM}/{access_policy}/servicePerimeters",
            json={
                "name": f"{access_policy}/servicePerimeters/p1",
                "status": {
                    "ingressPolicies": [
                        {
                            "ingressTo": {
                                "operations": [
                                    {
                                        "serviceName": "storage.s3nsapis.fr",
                                        "methodSelectors": [{"method": "google.storage.get"}],
                                    }
                                ]
                            }
                        }
                    ]
                },
            },
        )
        assert response.json()["error"]["details"][0]["rule"] == "vpc-sc-rule"

    def test_service_accounts_cannot_be_named_in_a_rule(self, client, access_policy):
        response = client.post(
            f"{ACM}/{access_policy}/servicePerimeters",
            json={
                "name": f"{access_policy}/servicePerimeters/p1",
                "status": {
                    "ingressPolicies": [{"ingressFrom": {"identities": ["serviceAccount:a@b.fr"]}}]
                },
            },
        )
        assert response.json()["error"]["details"][0]["rule"] == "vpc-sc-rule"

    def test_vpc_networks_cannot_be_named_as_a_source(self, client, access_policy):
        response = client.post(
            f"{ACM}/{access_policy}/servicePerimeters",
            json={
                "name": f"{access_policy}/servicePerimeters/p1",
                "status": {
                    "ingressPolicies": [
                        {"ingressFrom": {"sources": [{"resource": "//compute/networks/vpc"}]}}
                    ]
                },
            },
        )
        assert response.json()["error"]["details"][0]["rule"] == "vpc-sc-rule"

    def test_a_user_identity_is_still_allowed(self, client, access_policy):
        response = client.post(
            f"{ACM}/{access_policy}/servicePerimeters",
            json={
                "name": f"{access_policy}/servicePerimeters/p1",
                "status": {
                    "ingressPolicies": [{"ingressFrom": {"identities": ["user:a@example.fr"]}}]
                },
            },
        )
        assert response.status_code == 200


class TestAccessApproval:
    def test_settings_round_trip(self, client):
        assert client.get(f"{AA}/accessApprovalSettings").json()["notificationEmails"] == []
        updated = client.patch(
            f"{AA}/accessApprovalSettings",
            json={
                "notificationEmails": ["ops@example.fr"],
                "enrolledServices": [{"cloudProduct": "all"}],
            },
        ).json()
        assert updated["notificationEmails"] == ["ops@example.fr"]
        assert client.get(f"{AA}/accessApprovalSettings").json()["enrolledServices"]
        assert client.delete(f"{AA}/accessApprovalSettings").status_code == 200
        assert client.get(f"{AA}/accessApprovalSettings").json()["notificationEmails"] == []

    def test_request_lifecycle(self, client):
        request = client.post(
            f"{AA}/approvalRequests", json={"requestedReasonDetail": "support case 42"}
        ).json()
        assert client.get(f"/accessapproval/v1/{request['name']}").status_code == 200
        assert (
            len(client.get(f"{AA}/approvalRequests?filter=PENDING").json()["approvalRequests"]) == 1
        )
        approved = client.post(f"/accessapproval/v1/{request['name']}:approve", json={}).json()
        assert approved["approve"]["approveTime"]
        assert (
            len(client.get(f"{AA}/approvalRequests?filter=APPROVED").json()["approvalRequests"])
            == 1
        )
        assert client.get(f"{AA}/approvalRequests?filter=PENDING").json()["approvalRequests"] == []

    def test_an_approved_request_cannot_be_dismissed(self, client):
        request = client.post(f"{AA}/approvalRequests", json={}).json()
        client.post(f"/accessapproval/v1/{request['name']}:approve", json={})
        assert client.post(f"/accessapproval/v1/{request['name']}:dismiss").status_code == 400

    def test_a_dismissed_request_cannot_be_approved(self, client):
        request = client.post(f"{AA}/approvalRequests", json={}).json()
        client.post(f"/accessapproval/v1/{request['name']}:dismiss")
        assert (
            client.post(f"/accessapproval/v1/{request['name']}:approve", json={}).status_code == 400
        )

    def test_only_an_approved_request_can_be_invalidated(self, client):
        request = client.post(f"{AA}/approvalRequests", json={}).json()
        assert client.post(f"/accessapproval/v1/{request['name']}:invalidate").status_code == 400
        client.post(f"/accessapproval/v1/{request['name']}:approve", json={})
        assert client.post(f"/accessapproval/v1/{request['name']}:invalidate").status_code == 200
