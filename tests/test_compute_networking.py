"""Load balancing, Cloud Armor, Cloud NGFW and hybrid connectivity — all Compute Engine.

The sharpest assertions here are the global-scope refusals: a load-balancing configuration
copied from a Google Cloud tutorial reaches for global resources first, and Cloud de Confiance
has none.
"""

from __future__ import annotations

import pytest

from .conftest import PROJECT

BASE = f"/compute/v1/projects/{PROJECT}"
REGION = "u-france-east1"
REGIONAL = f"{BASE}/regions/{REGION}"


@pytest.fixture
def vpc(client) -> str:
    client.post(f"{BASE}/global/networks", json={"name": "vpc-main"})
    client.post(
        f"{REGIONAL}/subnetworks",
        json={"name": "sub-main", "network": "vpc-main", "ipCidrRange": "10.10.0.0/24"},
    )
    return "vpc-main"


class TestLoadBalancing:
    @pytest.fixture
    def health_check(self, client) -> str:
        response = client.post(
            f"{REGIONAL}/healthChecks",
            json={"name": "hc-1", "type": "HTTP", "httpHealthCheck": {"port": 8080}},
        )
        assert response.json()["status"] == "DONE"
        return f"{REGIONAL}/healthChecks/hc-1"

    @pytest.fixture
    def backend_service(self, client, health_check) -> str:
        client.post(
            f"{REGIONAL}/backendServices",
            json={
                "name": "bes-1",
                "loadBalancingScheme": "INTERNAL_MANAGED",
                "healthChecks": [health_check],
            },
        )
        return f"{REGIONAL}/backendServices/bes-1"

    def test_health_check_defaults(self, client, health_check):
        body = client.get(health_check).json()
        assert body["httpHealthCheck"] == {"port": 8080, "proxyHeader": "NONE", "requestPath": "/"}
        assert body["checkIntervalSec"] == 5
        assert body["selfLink"].endswith(f"/regions/{REGION}/healthChecks/hc-1")

    def test_backend_service_defaults(self, client, backend_service):
        body = client.get(backend_service).json()
        assert body["connectionDraining"]["drainingTimeoutSec"] == 300
        assert body["enableCDN"] is False

    def test_request_logging_is_off_until_it_is_asked_for(self, client, backend_service):
        assert client.get(backend_service).json()["logConfig"] == {
            "enable": False,
            "sampleRate": 0,
        }

    def test_request_logging_can_be_turned_on_by_patch(self, client, backend_service):
        """Ignoring logConfig on patch left the change proposed by every later plan."""
        response = client.patch(
            backend_service, json={"logConfig": {"enable": True, "sampleRate": 1.0}}
        )
        assert response.status_code == 200
        assert client.get(backend_service).json()["logConfig"] == {
            "enable": True,
            "sampleRate": 1.0,
        }

    def test_locality_lb_policy_is_echoed_only_when_it_was_sent(self, client, backend_service):
        """Defaulting it made every `tofu plan` propose removing a policy nobody asked for."""
        assert "localityLbPolicy" not in client.get(backend_service).json()
        client.post(
            f"{REGIONAL}/backendServices",
            json={"name": "bes-lb", "localityLbPolicy": "LEAST_REQUEST"},
        )
        assert (
            client.get(f"{REGIONAL}/backendServices/bes-lb").json()["localityLbPolicy"]
            == "LEAST_REQUEST"
        )

    def test_full_regional_chain(self, client, vpc, backend_service):
        del vpc
        client.post(f"{REGIONAL}/urlMaps", json={"name": "um-1", "defaultService": backend_service})
        client.post(
            f"{REGIONAL}/targetHttpProxies",
            json={"name": "px-1", "urlMap": f"{REGIONAL}/urlMaps/um-1"},
        )
        response = client.post(
            f"{REGIONAL}/forwardingRules",
            json={
                "name": "fr-1",
                "target": f"{REGIONAL}/targetHttpProxies/px-1",
                "loadBalancingScheme": "INTERNAL_MANAGED",
                "network": "vpc-main",
                "subnetwork": "sub-main",
                "portRange": "80",
            },
        )
        assert response.json()["status"] == "DONE"
        rule = client.get(f"{REGIONAL}/forwardingRules/fr-1").json()
        assert rule["IPAddress"].startswith("10.200.")
        assert rule["networkTier"] == "PREMIUM"

    def test_an_external_rule_gets_an_external_address(self, client):
        client.post(
            f"{REGIONAL}/forwardingRules",
            json={"name": "fr-ext", "loadBalancingScheme": "EXTERNAL_MANAGED"},
        )
        assert (
            client.get(f"{REGIONAL}/forwardingRules/fr-ext")
            .json()["IPAddress"]
            .startswith("34.140.")
        )

    def test_addresses_are_stable_across_reads(self, client):
        client.post(f"{REGIONAL}/forwardingRules", json={"name": "fr-1"})
        first = client.get(f"{REGIONAL}/forwardingRules/fr-1").json()["IPAddress"]
        assert client.get(f"{REGIONAL}/forwardingRules/fr-1").json()["IPAddress"] == first

    def test_list_patch_and_delete(self, client, backend_service):
        assert len(client.get(f"{REGIONAL}/backendServices").json()["items"]) == 1
        client.patch(backend_service, json={"timeoutSec": 60})
        assert client.get(backend_service).json()["timeoutSec"] == 60
        assert client.delete(backend_service).json()["status"] == "DONE"
        assert client.get(backend_service).status_code == 404

    def test_duplicate_is_rejected(self, client, health_check):
        del health_check
        response = client.post(f"{REGIONAL}/healthChecks", json={"name": "hc-1"})
        assert response.status_code == 409

    def test_name_is_required(self, client):
        assert client.post(f"{REGIONAL}/healthChecks", json={}).status_code == 400

    def test_ssl_certificate_never_returns_the_private_key(self, client):
        client.post(
            f"{REGIONAL}/sslCertificates",
            json={"name": "cert-1", "certificate": "---cert---", "privateKey": "---secret---"},
        )
        body = client.get(f"{REGIONAL}/sslCertificates/cert-1").json()
        assert body["type"] == "SELF_MANAGED"
        assert "privateKey" not in body

    def test_target_pools_and_tcp_proxies(self, client, backend_service):
        assert (
            client.post(
                f"{REGIONAL}/targetTcpProxies", json={"name": "tp-1", "service": backend_service}
            ).status_code
            == 200
        )
        assert client.post(f"{REGIONAL}/targetPools", json={"name": "pool-1"}).status_code == 200
        assert len(client.get(f"{REGIONAL}/targetPools").json()["items"]) == 1

    def test_operations_are_listed_regionally(self, client, health_check):
        del health_check
        operations = client.get(f"{REGIONAL}/operations").json()["items"]
        assert operations and operations[0]["status"] == "DONE"


class TestLoadBalancingRestrictions:
    @pytest.mark.parametrize(
        "collection",
        ["backendServices", "urlMaps", "targetHttpProxies", "forwardingRules", "healthChecks"],
    )
    def test_global_load_balancer_resources_do_not_exist(self, client, collection):
        response = client.post(f"{BASE}/global/{collection}", json={"name": "g"})
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "load-balancer-scope"
        assert "regional" in response.json()["error"]["message"]

    def test_standard_network_tier_does_not_exist(self, client):
        response = client.post(
            f"{REGIONAL}/forwardingRules", json={"name": "fr-1", "networkTier": "STANDARD"}
        )
        assert response.json()["error"]["details"][0]["rule"] == "network-tier"

    def test_google_managed_certificates_are_not_available(self, client):
        response = client.post(
            f"{REGIONAL}/sslCertificates",
            json={"name": "cert-1", "managed": {"domains": ["app.example.fr"]}},
        )
        assert response.json()["error"]["details"][0]["rule"] == "certificate-manager"

    def test_cloud_cdn_is_not_available(self, client):
        response = client.post(
            f"{REGIONAL}/backendServices", json={"name": "bes-cdn", "enableCDN": True}
        )
        assert response.json()["error"]["details"][0]["rule"] == "backend-type"

    def test_backend_buckets_are_not_available(self, client):
        response = client.post(
            f"{REGIONAL}/backendServices",
            json={
                "name": "bes-b",
                "backends": [{"group": f"{BASE}/global/backendBuckets/static"}],
            },
        )
        assert response.json()["error"]["details"][0]["rule"] == "backend-type"

    def test_a_zone_is_not_a_region(self, client):
        response = client.post(f"{BASE}/regions/{REGION}-a/healthChecks", json={"name": "hc-1"})
        assert response.status_code == 400


class TestCloudArmor:
    @pytest.fixture
    def policy(self, client) -> str:
        assert (
            client.post(f"{REGIONAL}/securityPolicies", json={"name": "armor-1"}).status_code == 200
        )
        return f"{REGIONAL}/securityPolicies/armor-1"

    def test_a_new_policy_has_the_default_allow_rule(self, client, policy):
        rules = client.get(policy).json()["rules"]
        assert [rule["priority"] for rule in rules] == [2147483647]
        assert rules[0]["action"] == "allow"

    def test_rules_are_added_in_priority_order(self, client, policy):
        client.post(
            f"{policy}/addRule",
            json={
                "priority": 2000,
                "action": "deny(403)",
                "match": {"versionedExpr": "SRC_IPS_V1", "config": {"srcIpRanges": ["1.2.3.4"]}},
            },
        )
        client.post(f"{policy}/addRule", json={"priority": 1000, "action": "allow"})
        assert [rule["priority"] for rule in client.get(policy).json()["rules"]] == [
            1000,
            2000,
            2147483647,
        ]

    def test_rate_limiting_survives_the_round_trip(self, client, policy):
        """Rate limiting is the part of Cloud Armor Cloud de Confiance does sell, so a rule
        that carries it has to read back unchanged rather than lose the block."""
        client.post(
            f"{policy}/addRule",
            json={
                "priority": 2000,
                "action": "rate_based_ban",
                "rateLimitOptions": {
                    "enforceOnKey": "IP",
                    "conformAction": "allow",
                    "exceedAction": "deny(429)",
                    "banDurationSec": 300,
                    "rateLimitThreshold": {"count": 100, "intervalSec": 60},
                },
            },
        )
        options = client.get(f"{policy}/getRule?priority=2000").json()["rateLimitOptions"]
        assert options["enforceOnKey"] == "IP"
        assert options["exceedAction"] == "deny(429)"
        assert options["banDurationSec"] == 300
        assert options["rateLimitThreshold"] == {"count": 100, "intervalSec": 60}

    def test_rules_without_rate_limiting_omit_the_block(self, client, policy):
        """Echoing an empty one back is drift on every other rule in the policy."""
        client.post(f"{policy}/addRule", json={"priority": 1000, "action": "deny(403)"})
        assert "rateLimitOptions" not in client.get(f"{policy}/getRule?priority=1000").json()

    def test_get_and_remove_a_rule(self, client, policy):
        client.post(f"{policy}/addRule", json={"priority": 1000, "action": "deny(403)"})
        assert client.get(f"{policy}/getRule?priority=1000").json()["action"] == "deny(403)"
        assert client.post(f"{policy}/removeRule?priority=1000").json()["status"] == "DONE"
        assert client.get(f"{policy}/getRule?priority=1000").status_code == 404

    def test_patching_a_rule(self, client, policy):
        client.post(f"{policy}/addRule", json={"priority": 1000, "action": "allow"})
        client.post(f"{policy}/patchRule?priority=1000", json={"action": "deny(404)"})
        assert client.get(f"{policy}/getRule?priority=1000").json()["action"] == "deny(404)"

    def test_a_duplicate_priority_is_rejected(self, client, policy):
        client.post(f"{policy}/addRule", json={"priority": 1000, "action": "allow"})
        response = client.post(f"{policy}/addRule", json={"priority": 1000, "action": "deny(403)"})
        assert response.status_code == 409

    def test_the_default_rule_cannot_be_removed(self, client, policy):
        response = client.post(f"{policy}/removeRule?priority=2147483647")
        assert response.status_code == 400
        assert "default rule" in response.json()["error"]["message"]

    @pytest.mark.parametrize("field", ["securityPolicy", "security_policy"])
    def test_attaching_a_policy_to_a_backend_service(self, client, policy, field):
        """Provider 8.x sends the proto name, ``security_policy``; client libraries camelCase."""
        client.post(f"{REGIONAL}/backendServices", json={"name": "bes-1"})
        response = client.post(
            f"{REGIONAL}/backendServices/bes-1/setSecurityPolicy",
            json={field: policy},
        )
        assert response.json()["status"] == "DONE"
        assert client.get(f"{REGIONAL}/backendServices/bes-1").json()["securityPolicy"] == policy

    def test_adaptive_protection_needs_enterprise(self, client):
        response = client.post(
            f"{REGIONAL}/securityPolicies",
            json={
                "name": "a2",
                "adaptiveProtectionConfig": {"layer7DdosDefenseConfig": {"enable": True}},
            },
        )
        assert response.json()["error"]["details"][0]["rule"] == "armor-tier"

    def test_adaptive_protection_turned_off_is_accepted(self, client):
        response = client.post(
            f"{REGIONAL}/securityPolicies",
            json={
                "name": "a4",
                "adaptiveProtectionConfig": {"layer7DdosDefenseConfig": {"enable": False}},
            },
        )
        assert response.status_code == 200

    @pytest.mark.parametrize("policy_type", ["CLOUD_ARMOR_EDGE", "CLOUD_ARMOR_NETWORK"])
    def test_edge_policies_do_not_exist(self, client, policy_type):
        response = client.post(
            f"{REGIONAL}/securityPolicies", json={"name": "a3", "type": policy_type}
        )
        assert response.json()["error"]["details"][0]["rule"] == "armor-tier"

    def test_recaptcha_actions_are_refused(self, client, policy):
        response = client.post(f"{policy}/addRule", json={"priority": 2000, "action": "redirect"})
        assert response.json()["error"]["details"][0]["rule"] == "armor-tier"
        assert "reCAPTCHA" in response.json()["error"]["message"]

    def test_bot_management_rules_are_refused(self, client, policy):
        response = client.post(
            f"{policy}/addRule",
            json={
                "priority": 2100,
                "action": "deny(403)",
                "match": {"expr": {"expression": "evaluatePreconfiguredWaf('bot-v1-stable')"}},
            },
        )
        assert response.json()["error"]["details"][0]["rule"] == "armor-tier"


class TestCloudNgfw:
    @pytest.fixture
    def policy(self, client) -> str:
        response = client.post(
            f"{BASE}/global/networkFirewallPolicies", json={"name": "fw-1", "shortName": "fw1"}
        )
        assert response.json()["status"] == "DONE"
        return f"{BASE}/global/networkFirewallPolicies/fw-1"

    def test_rule_lifecycle(self, client, policy):
        client.post(
            f"{policy}/addRule",
            json={
                "priority": 1000,
                "action": "allow",
                "direction": "INGRESS",
                "match": {
                    "srcIpRanges": ["10.0.0.0/8"],
                    "layer4Configs": [{"ipProtocol": "tcp", "ports": ["443"]}],
                },
            },
        )
        body = client.get(policy).json()
        assert body["ruleTupleCount"] == 1
        assert client.get(f"{policy}/getRule?priority=1000").json()["direction"] == "INGRESS"
        assert client.post(f"{policy}/removeRule?priority=1000").json()["status"] == "DONE"
        assert client.get(policy).json()["ruleTupleCount"] == 0

    def test_ingress_and_egress_can_share_a_priority(self, client, policy):
        client.post(f"{policy}/addRule", json={"priority": 1000, "direction": "INGRESS"})
        response = client.post(f"{policy}/addRule", json={"priority": 1000, "direction": "EGRESS"})
        assert response.status_code == 200

    def test_a_duplicate_direction_and_priority_is_rejected(self, client, policy):
        client.post(f"{policy}/addRule", json={"priority": 1000, "direction": "INGRESS"})
        response = client.post(f"{policy}/addRule", json={"priority": 1000, "direction": "INGRESS"})
        assert response.status_code == 409

    def test_association_with_a_network(self, client, vpc, policy):
        del vpc
        response = client.post(
            f"{policy}/addAssociation",
            json={"name": "assoc-1", "attachmentTarget": f"{BASE}/global/networks/vpc-main"},
        )
        assert response.json()["status"] == "DONE"
        assert client.get(policy).json()["associations"][0]["name"] == "assoc-1"

    def test_list_and_delete(self, client, policy):
        assert len(client.get(f"{BASE}/global/networkFirewallPolicies").json()["items"]) == 1
        assert client.delete(policy).json()["status"] == "DONE"
        assert client.get(policy).status_code == 404

    def test_tls_inspection_needs_the_enterprise_tier(self, client, policy):
        response = client.post(
            f"{policy}/addRule", json={"priority": 2000, "action": "allow", "tlsInspect": True}
        )
        assert response.json()["error"]["details"][0]["rule"] == "ngfw-tier"

    def test_security_profile_groups_need_the_enterprise_tier(self, client, policy):
        response = client.post(
            f"{policy}/addRule",
            json={
                "priority": 2000,
                "action": "apply_security_profile_group",
                "securityProfileGroup": "//networksecurity/spg",
            },
        )
        assert response.json()["error"]["details"][0]["rule"] == "ngfw-tier"


class TestHybridConnectivity:
    @pytest.fixture
    def router(self, client, vpc) -> str:
        del vpc
        response = client.post(
            f"{REGIONAL}/routers",
            json={
                "name": "rtr-1",
                "network": "vpc-main",
                "bgp": {"asn": 64514},
                "nats": [
                    {
                        "name": "nat-1",
                        "natIpAllocateOption": "AUTO_ONLY",
                        "sourceSubnetworkIpRangesToNat": "ALL_SUBNETWORKS_ALL_IP_RANGES",
                    }
                ],
            },
        )
        assert response.json()["status"] == "DONE"
        return f"{REGIONAL}/routers/rtr-1"

    def test_cloud_nat_lives_inside_the_router(self, client, router):
        body = client.get(router).json()
        assert body["bgp"]["asn"] == 64514
        assert body["nats"][0]["name"] == "nat-1"
        assert body["nats"][0]["natIps"]
        assert body["nats"][0]["minPortsPerVm"] == 64

    def test_router_status_reports_the_nat(self, client, router):
        status = client.get(f"{router}/getRouterStatus").json()["result"]
        assert status["natStatus"][0]["name"] == "nat-1"

    def test_patch_replaces_the_nat_configuration(self, client, router):
        client.patch(router, json={"nats": [{"name": "nat-2", "minPortsPerVm": 128}]})
        nats = client.get(router).json()["nats"]
        assert [nat["name"] for nat in nats] == ["nat-2"]
        assert nats[0]["minPortsPerVm"] == 128

    def test_manual_nat_needs_addresses(self, client, vpc):
        del vpc
        response = client.post(
            f"{REGIONAL}/routers",
            json={
                "name": "rtr-2",
                "network": "vpc-main",
                "nats": [{"name": "n", "natIpAllocateOption": "MANUAL_ONLY"}],
            },
        )
        assert response.status_code == 400
        assert "natIps" in response.json()["error"]["message"]

    def test_a_router_needs_an_existing_network(self, client):
        response = client.post(f"{REGIONAL}/routers", json={"name": "rtr-3", "network": "default"})
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "default-network"

    def test_ha_vpn_gateway_has_two_interfaces(self, client, vpc):
        del vpc
        client.post(f"{REGIONAL}/vpnGateways", json={"name": "vgw-1", "network": "vpc-main"})
        body = client.get(f"{REGIONAL}/vpnGateways/vgw-1").json()
        assert len(body["vpnInterfaces"]) == 2
        assert body["vpnInterfaces"][0]["ipAddress"].startswith("35.242.")

    def test_vpn_tunnel_never_returns_the_shared_secret(self, client, vpc, router):
        del vpc
        client.post(f"{REGIONAL}/vpnGateways", json={"name": "vgw-1", "network": "vpc-main"})
        client.post(
            f"{BASE}/global/externalVpnGateways",
            json={"name": "egw-1", "interfaces": [{"id": 0, "ipAddress": "203.0.113.1"}]},
        )
        client.post(
            f"{REGIONAL}/vpnTunnels",
            json={
                "name": "tun-1",
                "vpnGateway": f"{REGIONAL}/vpnGateways/vgw-1",
                "peerExternalGateway": f"{BASE}/global/externalVpnGateways/egw-1",
                "router": router,
                "sharedSecret": "s3cret",
            },
        )
        body = client.get(f"{REGIONAL}/vpnTunnels/tun-1").json()
        assert body["status"] == "ESTABLISHED"
        assert "sharedSecret" not in body
        assert body["sharedSecretHash"]

    def test_a_tunnel_needs_a_shared_secret(self, client):
        assert client.post(f"{REGIONAL}/vpnTunnels", json={"name": "tun-2"}).status_code == 400

    def test_dedicated_interconnect_and_attachment(self, client, router):
        client.post(
            f"{BASE}/global/interconnects",
            json={
                "name": "ic-1",
                "interconnectType": "DEDICATED",
                "linkType": "LINK_TYPE_ETHERNET_10G_LR",
                "location": "fr-par-zone1",
            },
        )
        assert client.get(f"{BASE}/global/interconnects/ic-1").json()["state"] == "ACTIVE"
        response = client.post(
            f"{REGIONAL}/interconnectAttachments",
            json={
                "name": "att-1",
                "interconnect": f"{BASE}/global/interconnects/ic-1",
                "router": router,
            },
        )
        assert response.json()["status"] == "DONE"
        attachment = client.get(f"{REGIONAL}/interconnectAttachments/att-1").json()
        assert attachment["cloudRouterIpAddress"].startswith("169.254.")

    def test_partner_interconnect_attachment(self, client, router):
        response = client.post(
            f"{REGIONAL}/interconnectAttachments",
            json={
                "name": "att-partner",
                "type": "PARTNER",
                "router": router,
                "edgeAvailabilityDomain": "AVAILABILITY_DOMAIN_1",
            },
        )
        assert response.json()["status"] == "DONE"
        attachment = client.get(f"{REGIONAL}/interconnectAttachments/att-partner").json()
        assert attachment["type"] == "PARTNER"
        assert attachment["edgeAvailabilityDomain"] == "AVAILABILITY_DOMAIN_1"
        assert attachment["pairingKey"]

    def test_customers_cannot_order_a_partner_interconnect(self, client):
        response = client.post(
            f"{BASE}/global/interconnects", json={"name": "ic-p", "interconnectType": "PARTNER"}
        )
        assert response.status_code == 400
        assert "interconnectAttachment" in response.json()["error"]["message"]

    @pytest.mark.parametrize(
        "payload",
        [
            {"name": "ic-2", "interconnectType": "IT_PRIVATE"},
            {"name": "ic-3", "interconnectType": "DEDICATED", "remoteLocation": "aws-eu-west-3"},
        ],
    )
    def test_cross_cloud_and_other_interconnects_are_refused(self, client, payload):
        response = client.post(f"{BASE}/global/interconnects", json=payload)
        assert response.json()["error"]["details"][0]["rule"] == "interconnect-type"

    def test_delete_cascade_for_routers_and_gateways(self, client, vpc, router):
        del vpc
        assert client.delete(router).json()["status"] == "DONE"
        assert client.get(router).status_code == 404
