"""Cloud DNS — private zones only, and both ways of writing records."""

from __future__ import annotations

import pytest

from .conftest import PROJECT

BASE = f"/dns/v1/projects/{PROJECT}"
APEX = "internal.example.fr."


@pytest.fixture
def zone(client) -> str:
    response = client.post(
        f"{BASE}/managedZones",
        json={
            "name": "internal",
            "dnsName": APEX,
            "visibility": "private",
            "privateVisibilityConfig": {"networks": [{"networkUrl": "vpc-main"}]},
        },
    )
    assert response.status_code == 200
    return "internal"


class TestManagedZones:
    def test_zone_is_private_with_name_servers(self, client, zone):
        body = client.get(f"{BASE}/managedZones/{zone}").json()
        assert body["visibility"] == "private"
        assert len(body["nameServers"]) == 4
        assert body["kind"] == "dns#managedZone"

    def test_zone_id_is_stable_across_processes(self, client, zone):
        """Built from a seeded hash, not ``hash()``, which is salted per process."""
        first = client.get(f"{BASE}/managedZones/{zone}").json()["id"]
        assert first.isdigit()
        assert client.get(f"{BASE}/managedZones/{zone}").json()["id"] == first

    def test_apex_soa_and_ns_records_are_created(self, client, zone):
        types = {
            record["type"]
            for record in client.get(f"{BASE}/managedZones/{zone}/rrsets").json()["rrsets"]
        }
        assert types == {"SOA", "NS"}

    def test_list_patch_and_duplicate(self, client, zone):
        assert len(client.get(f"{BASE}/managedZones").json()["managedZones"]) == 1
        patched = client.patch(f"{BASE}/managedZones/{zone}", json={"description": "new"})
        assert patched.json()["description"] == "new"
        response = client.post(f"{BASE}/managedZones", json={"name": zone, "dnsName": APEX})
        assert response.status_code == 409

    def test_dns_name_must_be_fully_qualified(self, client):
        response = client.post(f"{BASE}/managedZones", json={"name": "z", "dnsName": "example.fr"})
        assert response.status_code == 400
        assert "end with a dot" in response.json()["error"]["message"]

    def test_dns_name_is_required(self, client):
        assert client.post(f"{BASE}/managedZones", json={"name": "z"}).status_code == 400

    def test_a_zone_with_records_cannot_be_deleted(self, client, zone):
        client.post(
            f"{BASE}/managedZones/{zone}/rrsets",
            json={"name": f"app.{APEX}", "type": "A", "ttl": 300, "rrdatas": ["10.0.0.5"]},
        )
        assert client.delete(f"{BASE}/managedZones/{zone}").status_code == 400

    def test_an_empty_zone_can_be_deleted(self, client, zone):
        assert client.delete(f"{BASE}/managedZones/{zone}").status_code == 200
        assert client.get(f"{BASE}/managedZones/{zone}").status_code == 404


class TestRecordSets:
    def test_create_get_and_filter(self, client, zone):
        client.post(
            f"{BASE}/managedZones/{zone}/rrsets",
            json={"name": f"app.{APEX}", "type": "A", "ttl": 300, "rrdatas": ["10.0.0.5"]},
        )
        record = client.get(f"{BASE}/managedZones/{zone}/rrsets/app.{APEX}/A").json()
        assert record["rrdatas"] == ["10.0.0.5"]
        filtered = client.get(f"{BASE}/managedZones/{zone}/rrsets?type=A").json()["rrsets"]
        assert len(filtered) == 1

    def test_patch_and_delete(self, client, zone):
        client.post(
            f"{BASE}/managedZones/{zone}/rrsets",
            json={"name": f"app.{APEX}", "type": "A", "ttl": 300, "rrdatas": ["10.0.0.5"]},
        )
        patched = client.patch(f"{BASE}/managedZones/{zone}/rrsets/app.{APEX}/A", json={"ttl": 60})
        assert patched.json()["ttl"] == 60
        assert client.delete(f"{BASE}/managedZones/{zone}/rrsets/app.{APEX}/A").status_code == 200

    def test_record_name_must_be_fully_qualified(self, client, zone):
        response = client.post(
            f"{BASE}/managedZones/{zone}/rrsets",
            json={"name": "app", "type": "A", "rrdatas": ["10.0.0.5"]},
        )
        assert response.status_code == 400


class TestChanges:
    def test_a_change_applies_additions(self, client, zone):
        change = client.post(
            f"{BASE}/managedZones/{zone}/changes",
            json={
                "additions": [
                    {"name": f"app.{APEX}", "type": "A", "ttl": 300, "rrdatas": ["10.0.0.5"]}
                ]
            },
        ).json()
        assert change["status"] == "done"
        assert client.get(f"{BASE}/managedZones/{zone}/rrsets/app.{APEX}/A").status_code == 200

    def test_a_change_is_visible_to_the_per_record_api(self, client, zone):
        client.post(
            f"{BASE}/managedZones/{zone}/changes",
            json={
                "additions": [
                    {"name": f"app.{APEX}", "type": "A", "ttl": 300, "rrdatas": ["10.0.0.5"]}
                ]
            },
        )
        assert client.get(f"{BASE}/managedZones/{zone}/rrsets/app.{APEX}/A").json()["rrdatas"] == [
            "10.0.0.5"
        ]

    def test_delete_and_add_in_one_change_replaces_the_record(self, client, zone):
        record = {"name": f"app.{APEX}", "type": "A", "ttl": 300, "rrdatas": ["10.0.0.5"]}
        client.post(f"{BASE}/managedZones/{zone}/changes", json={"additions": [record]})
        replacement = {**record, "ttl": 60, "rrdatas": ["10.0.0.6"]}
        response = client.post(
            f"{BASE}/managedZones/{zone}/changes",
            json={"deletions": [record], "additions": [replacement]},
        )
        assert response.status_code == 200
        assert client.get(f"{BASE}/managedZones/{zone}/rrsets/app.{APEX}/A").json()["ttl"] == 60

    def test_adding_an_existing_record_without_deleting_it_conflicts(self, client, zone):
        record = {"name": f"app.{APEX}", "type": "A", "ttl": 300, "rrdatas": ["10.0.0.5"]}
        client.post(f"{BASE}/managedZones/{zone}/changes", json={"additions": [record]})
        response = client.post(f"{BASE}/managedZones/{zone}/changes", json={"additions": [record]})
        assert response.status_code == 409

    def test_deleting_a_record_that_does_not_exist_is_not_found(self, client, zone):
        response = client.post(
            f"{BASE}/managedZones/{zone}/changes",
            json={"deletions": [{"name": f"ghost.{APEX}", "type": "A", "rrdatas": []}]},
        )
        assert response.status_code == 404

    def test_changes_are_listed_and_fetchable(self, client, zone):
        change = client.post(
            f"{BASE}/managedZones/{zone}/changes",
            json={
                "additions": [
                    {"name": f"app.{APEX}", "type": "A", "ttl": 300, "rrdatas": ["10.0.0.5"]}
                ]
            },
        ).json()
        assert len(client.get(f"{BASE}/managedZones/{zone}/changes").json()["changes"]) == 1
        fetched = client.get(f"{BASE}/managedZones/{zone}/changes/{change['id']}")
        assert fetched.status_code == 200


class TestPolicies:
    def test_server_policy_lifecycle(self, client):
        assert (
            client.post(
                f"{BASE}/policies", json={"name": "pol-1", "enableInboundForwarding": True}
            ).status_code
            == 200
        )
        assert client.get(f"{BASE}/policies/pol-1").json()["enableInboundForwarding"] is True
        assert len(client.get(f"{BASE}/policies").json()["policies"]) == 1
        assert (
            client.patch(f"{BASE}/policies/pol-1", json={"enableLogging": True}).status_code == 200
        )
        assert client.delete(f"{BASE}/policies/pol-1").status_code == 200

    def test_response_policy_and_rules(self, client):
        client.post(f"{BASE}/responsePolicies", json={"responsePolicyName": "rp-1"})
        client.post(
            f"{BASE}/responsePolicies/rp-1/rules",
            json={
                "ruleName": "block",
                "dnsName": f"bad.{APEX}",
                "behavior": "bypassResponsePolicy",
            },
        )
        rules = client.get(f"{BASE}/responsePolicies/rp-1/rules").json()["responsePolicyRules"]
        assert rules[0]["ruleName"] == "block"
        assert client.delete(f"{BASE}/responsePolicies/rp-1/rules/block").status_code == 200

    def test_rule_on_an_absent_response_policy_is_not_found(self, client):
        response = client.post(f"{BASE}/responsePolicies/ghost/rules", json={"ruleName": "r"})
        assert response.status_code == 404


class TestS3nsRestrictions:
    def test_public_zones_are_not_available(self, client):
        response = client.post(
            f"{BASE}/managedZones",
            json={"name": "public", "dnsName": "example.fr.", "visibility": "public"},
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "dns-visibility"
        assert "private zones" in response.json()["error"]["message"]

    def test_a_zone_cannot_be_switched_to_public(self, client, zone):
        response = client.patch(f"{BASE}/managedZones/{zone}", json={"visibility": "public"})
        assert response.json()["error"]["details"][0]["rule"] == "dns-visibility"

    def test_warn_mode_lets_a_public_zone_through(self, lenient_client):
        response = lenient_client.post(
            f"{BASE}/managedZones",
            json={"name": "public", "dnsName": "example.fr.", "visibility": "public"},
        )
        assert response.status_code == 200
        assert response.json()["visibility"] == "private"
