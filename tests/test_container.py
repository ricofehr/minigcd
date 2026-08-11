"""GKE (container v1) — Autopilot only."""

from __future__ import annotations

import base64

import pytest

from .conftest import PROJECT

LOCATION = "u-france-east1"
BASE = f"/container/v1/projects/{PROJECT}/locations/{LOCATION}"


def _cluster_body(name: str = "cluster-1", **overrides) -> dict:
    cluster = {
        "name": name,
        "autopilot": {"enabled": True},
        "releaseChannel": {"channel": "REGULAR"},
        "network": "vpc-main",
    }
    cluster.update(overrides)
    return {"cluster": cluster}


@pytest.fixture
def vpc(client) -> str:
    """GKE enforces the 'no default network' rule, so the VPC has to exist first."""
    client.post(f"/compute/v1/projects/{PROJECT}/global/networks", json={"name": "vpc-main"})
    return "vpc-main"


@pytest.fixture
def cluster(client, vpc) -> str:
    del vpc
    assert client.post(f"{BASE}/clusters", json=_cluster_body()).status_code == 200
    return "cluster-1"


class TestClusters:
    def test_create_returns_a_completed_operation(self, client, vpc):
        del vpc
        body = client.post(f"{BASE}/clusters", json=_cluster_body()).json()
        assert body["status"] == "DONE"
        assert body["operationType"] == "CREATE_CLUSTER"
        assert body["targetLink"].endswith("/clusters/cluster-1")

    def test_cluster_is_autopilot_and_running(self, client, cluster):
        body = client.get(f"{BASE}/clusters/{cluster}").json()
        assert body["autopilot"] == {"enabled": True}
        assert body["status"] == "RUNNING"
        assert body["nodePools"] == []

    def test_private_nodes_are_echoed_where_the_provider_reads_them(self, client, vpc):
        """``masterIpv4CidrBlock`` coming back unset forces replacement on every plan, and
        the provider reads private nodes off networkConfig rather than privateClusterConfig."""
        del vpc
        client.post(
            f"{BASE}/clusters",
            json=_cluster_body(
                "cluster-private",
                privateClusterConfig={
                    "enablePrivateNodes": True,
                    "enablePrivateEndpoint": True,
                    "masterIpv4CidrBlock": "10.30.2.0/28",
                },
            ),
        )
        body = client.get(f"{BASE}/clusters/cluster-private").json()
        assert body["privateClusterConfig"]["enablePrivateNodes"] is True
        assert body["privateClusterConfig"]["enablePrivateEndpoint"] is True
        assert body["privateClusterConfig"]["masterIpv4CidrBlock"] == "10.30.2.0/28"
        assert body["networkConfig"]["defaultEnablePrivateNodes"] is True

    def test_a_public_cluster_reports_no_private_nodes(self, client, cluster):
        body = client.get(f"{BASE}/clusters/{cluster}").json()
        assert body["privateClusterConfig"]["enablePrivateNodes"] is False
        assert body["networkConfig"]["defaultEnablePrivateNodes"] is False

    def test_database_encryption_records_the_customer_managed_key(self, client, vpc):
        del vpc
        key = f"projects/{PROJECT}/locations/u-france-east1/keyRings/kr/cryptoKeys/k"
        client.post(
            f"{BASE}/clusters",
            json=_cluster_body(
                "cluster-cmek", databaseEncryption={"state": "ENCRYPTED", "keyName": key}
            ),
        )
        encryption = client.get(f"{BASE}/clusters/cluster-cmek").json()["databaseEncryption"]
        assert encryption == {"state": "ENCRYPTED", "keyName": key}

    def test_database_encryption_defaults_to_decrypted(self, client, cluster):
        encryption = client.get(f"{BASE}/clusters/{cluster}").json()["databaseEncryption"]
        assert encryption == {"state": "DECRYPTED"}

    def test_control_plane_endpoints_carry_private_access(self, client, vpc):
        """Where the current API — and the Terraform provider — keep control-plane
        reachability and the authorized ranges. Reading only the legacy fields saw neither."""
        del vpc
        client.post(
            f"{BASE}/clusters",
            json=_cluster_body(
                "cluster-endpoints",
                privateClusterConfig={
                    "enablePrivateNodes": True,
                    "masterIpv4CidrBlock": "10.30.2.0/28",
                },
                controlPlaneEndpointsConfig={
                    "ipEndpointsConfig": {
                        "enabled": True,
                        "enablePublicEndpoint": False,
                        "authorizedNetworksConfig": {
                            "enabled": True,
                            "cidrBlocks": [{"cidrBlock": "10.30.0.0/24", "displayName": "app"}],
                        },
                    }
                },
            ),
        )
        body = client.get(f"{BASE}/clusters/cluster-endpoints").json()
        ip_endpoints = body["controlPlaneEndpointsConfig"]["ipEndpointsConfig"]
        assert ip_endpoints["enablePublicEndpoint"] is False
        assert ip_endpoints["authorizedNetworksConfig"]["cidrBlocks"] == [
            {"cidrBlock": "10.30.0.0/24", "displayName": "app"}
        ]
        # The legacy fields answer the same thing, whichever spelling the caller reads.
        assert body["privateClusterConfig"]["enablePrivateEndpoint"] is True
        assert body["masterAuthorizedNetworksConfig"]["cidrBlocks"] == [
            {"cidrBlock": "10.30.0.0/24", "displayName": "app"}
        ]

    def test_master_authorized_networks_are_kept(self, client, vpc):
        del vpc
        client.post(
            f"{BASE}/clusters",
            json=_cluster_body(
                "cluster-authorized",
                masterAuthorizedNetworksConfig={
                    "cidrBlocks": [{"cidrBlock": "10.30.0.0/24", "displayName": "app subnet"}]
                },
            ),
        )
        config = client.get(f"{BASE}/clusters/cluster-authorized").json()[
            "masterAuthorizedNetworksConfig"
        ]
        assert config["enabled"] is True
        assert config["cidrBlocks"] == [{"cidrBlock": "10.30.0.0/24", "displayName": "app subnet"}]

    def test_workload_pool_uses_the_s3ns_domain(self, client, cluster):
        """S3NS uses ``s3ns.svc.id.goog``, not Google's ``svc.id.goog``."""
        body = client.get(f"{BASE}/clusters/{cluster}").json()
        assert body["workloadIdentityConfig"]["workloadPool"] == "demo-project.s3ns.svc.id.goog"

    def test_pod_density_is_capped_at_32(self, client, cluster):
        body = client.get(f"{BASE}/clusters/{cluster}").json()
        assert body["defaultMaxPodsConstraint"]["maxPodsPerNode"] == "32"

    def test_cluster_is_vpc_native(self, client, cluster):
        body = client.get(f"{BASE}/clusters/{cluster}").json()
        assert body["ipAllocationPolicy"]["useIpAliases"] is True

    def test_endpoint_and_ca_certificate_are_present(self, client, cluster):
        body = client.get(f"{BASE}/clusters/{cluster}").json()
        assert body["endpoint"].count(".") == 3
        decoded = base64.b64decode(body["masterAuth"]["clusterCaCertificate"]).decode()
        assert "minis3ns" in decoded

    def test_observability_points_at_the_s3ns_endpoints(self, client, cluster):
        body = client.get(f"{BASE}/clusters/{cluster}").json()
        assert body["loggingService"] == "logging.s3nsapis.fr/kubernetes"
        assert body["monitoringService"] == "monitoring.s3nsapis.fr/kubernetes"

    def test_name_is_required(self, client):
        assert client.post(f"{BASE}/clusters", json={"cluster": {}}).status_code == 400

    def test_duplicate_conflicts(self, client, cluster):
        del cluster
        assert client.post(f"{BASE}/clusters", json=_cluster_body()).status_code == 409

    def test_list(self, client, cluster):
        clusters = client.get(f"{BASE}/clusters").json()["clusters"]
        assert [item["name"] for item in clusters] == [cluster]

    def test_list_across_all_locations(self, client, cluster):
        del cluster
        wildcard = f"/container/v1/projects/{PROJECT}/locations/-/clusters"
        assert len(client.get(wildcard).json()["clusters"]) == 1

    def test_get_unknown(self, client):
        assert client.get(f"{BASE}/clusters/absent").status_code == 404

    def test_update_release_channel(self, client, cluster):
        client.put(
            f"{BASE}/clusters/{cluster}",
            json={"update": {"desiredReleaseChannel": {"channel": "STABLE"}}},
        )
        assert (
            client.get(f"{BASE}/clusters/{cluster}").json()["releaseChannel"]["channel"] == "STABLE"
        )

    def test_update_to_an_unavailable_channel_is_refused(self, client, cluster):
        response = client.put(
            f"{BASE}/clusters/{cluster}",
            json={"update": {"desiredReleaseChannel": {"channel": "RAPID"}}},
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "release-channel"

    def test_set_resource_labels(self, client, cluster):
        client.post(
            f"{BASE}/clusters/{cluster}:setResourceLabels",
            json={"resourceLabels": {"team": "devops"}},
        )
        assert client.get(f"{BASE}/clusters/{cluster}").json()["resourceLabels"] == {
            "team": "devops"
        }

    def test_delete(self, client, cluster):
        assert client.delete(f"{BASE}/clusters/{cluster}").status_code == 200
        assert client.get(f"{BASE}/clusters/{cluster}").status_code == 404


class TestOperations:
    def test_create_operation_is_retrievable(self, client, vpc):
        del vpc
        operation = client.post(f"{BASE}/clusters", json=_cluster_body()).json()
        fetched = client.get(f"{BASE}/operations/{operation['name']}").json()
        assert fetched["status"] == "DONE"
        assert fetched["location"] == LOCATION

    def test_list_operations(self, client, cluster):
        del cluster
        assert client.get(f"{BASE}/operations").json()["operations"]

    def test_unknown_operation(self, client):
        assert client.get(f"{BASE}/operations/absent").status_code == 404


class TestServerConfig:
    def test_only_stable_and_regular_channels_are_advertised(self, client):
        body = client.get(f"{BASE}/serverConfig").json()
        assert [channel["channel"] for channel in body["channels"]] == ["STABLE", "REGULAR"]

    def test_image_type_is_container_optimized_os(self, client):
        body = client.get(f"{BASE}/serverConfig").json()
        assert body["validImageTypes"] == ["COS_CONTAINERD"]

    def test_server_config_rejects_a_foreign_location(self, client):
        wrong = f"/container/v1/projects/{PROJECT}/locations/europe-west9/serverConfig"
        response = client.get(wrong)
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "single-region"


class TestEnumEncoding:
    """Generated REST clients request ``enum-encoding=int``, so channels arrive as numbers."""

    @pytest.mark.parametrize(
        ("encoded", "expected"),
        [(2, "REGULAR"), (3, "STABLE"), ("REGULAR", "REGULAR"), (None, None)],
    )
    def test_normalise_channel(self, encoded, expected):
        from minis3ns.application.services.container import normalise_channel

        assert normalise_channel(encoded) == expected

    def test_numeric_regular_channel_is_accepted(self, client, vpc):
        response = client.post(
            f"{BASE}/clusters",
            json={
                "cluster": {
                    "name": "numeric",
                    "autopilot": {"enabled": True},
                    "network": vpc,
                    "releaseChannel": {"channel": 2},
                }
            },
        )
        assert response.status_code == 200
        assert (
            client.get(f"{BASE}/clusters/numeric").json()["releaseChannel"]["channel"] == "REGULAR"
        )

    def test_numeric_rapid_channel_is_still_refused(self, client):
        response = client.post(
            f"{BASE}/clusters",
            json={
                "cluster": {
                    "name": "numeric-rapid",
                    "autopilot": {"enabled": True},
                    "releaseChannel": {"channel": 1},
                }
            },
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "release-channel"


class TestReviewRegressions:
    def test_a_cluster_needs_an_existing_network(self, client):
        """The 'no default network' rule was reachable through Compute but not through GKE."""
        response = client.post(f"{BASE}/clusters", json=_cluster_body("c-nonet"))
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "default-network"

    def test_the_default_network_is_refused_here_too(self, client):
        response = client.post(
            f"{BASE}/clusters",
            json={"cluster": {"name": "c-def", "autopilot": {"enabled": True}}},
        )
        assert response.status_code == 400
        assert "No default network is created" in response.json()["error"]["message"]

    def test_a_route_based_cluster_names_the_right_restriction(self, client, vpc):
        """It used to tell the user to enable Autopilot, which was already enabled."""
        response = client.post(
            f"{BASE}/clusters",
            json={
                "cluster": {
                    "name": "routed",
                    "autopilot": {"enabled": True},
                    "network": vpc,
                    "ipAllocationPolicy": {"useIpAliases": False},
                }
            },
        )
        assert response.status_code == 400
        error = response.json()["error"]
        assert error["details"][0]["rule"] == "vpc-native"
        assert "route-based" in error["message"]

    def test_requested_cidr_blocks_are_honoured(self, client, vpc):
        """Discarding them for hardcoded ranges gave terraform plan permanent drift."""
        client.post(
            f"{BASE}/clusters",
            json={
                "cluster": {
                    "name": "c-cidr",
                    "autopilot": {"enabled": True},
                    "network": vpc,
                    "ipAllocationPolicy": {
                        "useIpAliases": True,
                        "clusterIpv4CidrBlock": "172.16.0.0/14",
                        "servicesIpv4CidrBlock": "172.20.0.0/20",
                    },
                }
            },
        )
        body = client.get(f"{BASE}/clusters/c-cidr").json()
        assert body["clusterIpv4Cidr"] == "172.16.0.0/14"
        assert body["ipAllocationPolicy"]["servicesIpv4CidrBlock"] == "172.20.0.0/20"

    def test_autopilot_clusters_are_regional_only(self, client, vpc):
        zonal = f"/container/v1/projects/{PROJECT}/locations/u-france-east1-a/clusters"
        response = client.post(zonal, json=_cluster_body("c-zonal", network=vpc))
        assert response.status_code == 400
        assert "regional" in response.json()["error"]["message"]

    def test_node_auto_provisioning_defaults_are_present(self, client, vpc):
        """Omitting them panicked the Terraform provider's cluster Read."""
        client.post(f"{BASE}/clusters", json=_cluster_body("c-nap", network=vpc))
        autoscaling = client.get(f"{BASE}/clusters/c-nap").json()["autoscaling"]
        assert autoscaling["enableNodeAutoprovisioning"] is True
        assert autoscaling["autoprovisioningNodePoolDefaults"]["diskType"] == "hyperdisk-balanced"

    @pytest.mark.parametrize(
        "cluster",
        [
            {"name": "n1", "autopilot": None},
            {"name": "n1", "autopilot": {"enabled": True}, "releaseChannel": None},
            {"name": "n1", "autopilot": {"enabled": True}, "ipAllocationPolicy": "x"},
            {"name": 42, "autopilot": {"enabled": True}},
        ],
    )
    def test_wrong_types_are_client_errors_not_crashes(self, client, cluster):
        response = client.post(f"{BASE}/clusters", json={"cluster": cluster})
        assert response.status_code == 400, response.text
