"""Cloud DNS v1.

Only private zones exist in Cloud de Confiance — there is no public DNS resolution and no
reverse lookup of public addresses — so a zone whose ``visibility`` is anything but
``private`` is refused: https://documentation.s3ns.fr/dns/docs/tpc-differences

Records can be written two ways, and both are implemented because clients are split between
them: ``changes.create`` (the original transactional API, which is what the Terraform provider
and ``gcloud dns record-sets transaction`` use) and the newer per-record ``resourceRecordSets``
CRUD. Both land on the same store, so a record created one way is visible to the other.
"""

from __future__ import annotations

from typing import Any

from ...domain.errors import AlreadyExists, InvalidArgument, NotFound
from ...domain.names import numeric_id, validate_gce_name
from ..payload import as_dict, as_dict_list, as_int, as_str
from .base import ServiceDeps

ZONES = "dns_managed_zones"
RECORDS = "dns_record_sets"
CHANGES = "dns_changes"
POLICIES = "dns_policies"
RESPONSE_POLICIES = "dns_response_policies"
RESPONSE_POLICY_RULES = "dns_response_policy_rules"

PRIVATE = "private"
SOA_TTL = 21600
NS_TTL = 21600


class CloudDnsService:
    """Use cases for dns.s3nsapis.fr."""

    def __init__(self, deps: ServiceDeps):
        self.deps = deps

    # --- managed zones ------------------------------------------------------------------

    def create_zone(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        name = as_str(payload, "name")
        if not name:
            raise InvalidArgument("Field 'name' is required.")
        validate_gce_name("managed zone", name)
        dns_name = as_str(payload, "dnsName")
        if not dns_name:
            raise InvalidArgument("Field 'dnsName' is required.")
        if not dns_name.endswith("."):
            raise InvalidArgument(
                f"Field 'dnsName' must be fully qualified and end with a dot, got {dns_name!r}."
            )
        self.deps.parity.check_zone_visibility(as_str(payload, "visibility", PRIVATE))

        key = self._key(project_id, name)
        if self.deps.store.get(ZONES, key) is not None:
            raise AlreadyExists(f"The managed zone {name!r} already exists.")

        zone = {
            "kind": "dns#managedZone",
            "name": name,
            "dnsName": dns_name,
            "description": as_str(payload, "description"),
            "id": numeric_id(f"{project_id}/{name}"),
            "nameServers": [
                f"ns-cloud-{letter}1.{self.deps.universe.api_domain}." for letter in "abcd"
            ],
            "creationTime": self.deps.clock.now_rfc3339(),
            "visibility": PRIVATE,
            "labels": as_dict(payload, "labels"),
            "privateVisibilityConfig": self._visibility_config(payload),
            "cloudLoggingConfig": {
                "kind": "dns#managedZoneCloudLoggingConfig",
                "enableLogging": bool(as_dict(payload, "cloudLoggingConfig").get("enableLogging")),
            },
        }
        for optional in ("forwardingConfig", "peeringConfig", "dnssecConfig"):
            if payload.get(optional):
                zone[optional] = payload[optional]
        self.deps.store.put(ZONES, key, zone)
        self._seed_apex_records(project_id, zone)
        return zone

    def get_zone(self, project_id: str, name: str) -> dict[str, Any]:
        zone = self.deps.store.get(ZONES, self._key(project_id, name))
        if zone is None:
            raise NotFound(f"The managed zone {name!r} does not exist.")
        return zone

    def list_zones(self, project_id: str) -> dict[str, Any]:
        return {
            "kind": "dns#managedZonesListResponse",
            "managedZones": [zone for _, zone in self.deps.store.scan(ZONES, f"{project_id}/")],
        }

    def patch_zone(self, project_id: str, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        zone = self.get_zone(project_id, name)
        if "visibility" in payload:
            self.deps.parity.check_zone_visibility(as_str(payload, "visibility"))
        for field in (
            "description",
            "labels",
            "forwardingConfig",
            "peeringConfig",
            "dnssecConfig",
            "cloudLoggingConfig",
        ):
            if field in payload:
                zone[field] = payload[field]
        if "privateVisibilityConfig" in payload:
            zone["privateVisibilityConfig"] = self._visibility_config(payload)
        self.deps.store.put(ZONES, self._key(project_id, name), zone)
        return zone

    def delete_zone(self, project_id: str, name: str) -> None:
        zone = self.get_zone(project_id, name)
        records = [
            record
            for _, record in self.deps.store.scan(RECORDS, f"{project_id}/{name}/")
            if record["type"] not in ("SOA", "NS")
        ]
        if records:
            raise InvalidArgument(
                f"The managed zone {name!r} still contains {len(records)} record set(s) besides "
                "the apex SOA and NS records; delete them first."
            )
        self.deps.store.delete(ZONES, self._key(project_id, name))
        for collection in (RECORDS, CHANGES):
            for key, _ in list(self.deps.store.scan(collection, f"{project_id}/{name}/")):
                self.deps.store.delete(collection, key)
        del zone

    # --- record sets --------------------------------------------------------------------

    def create_record_set(
        self, project_id: str, zone_name: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self.get_zone(project_id, zone_name)
        record = self._build_record(payload)
        key = self._record_key(project_id, zone_name, record["name"], record["type"])
        if self.deps.store.get(RECORDS, key) is not None:
            raise AlreadyExists(
                f"The record set {record['name']!r} of type {record['type']!r} already exists."
            )
        self.deps.store.put(RECORDS, key, record)
        return record

    def get_record_set(
        self, project_id: str, zone_name: str, name: str, record_type: str
    ) -> dict[str, Any]:
        record = self.deps.store.get(
            RECORDS, self._record_key(project_id, zone_name, name, record_type)
        )
        if record is None:
            raise NotFound(f"The record set {name!r} of type {record_type!r} does not exist.")
        return record

    def list_record_sets(
        self, project_id: str, zone_name: str, name: str = "", record_type: str = ""
    ) -> dict[str, Any]:
        self.get_zone(project_id, zone_name)
        records = [
            record
            for _, record in self.deps.store.scan(RECORDS, f"{project_id}/{zone_name}/")
            if (not name or record["name"] == name)
            and (not record_type or record["type"] == record_type)
        ]
        return {"kind": "dns#resourceRecordSetsListResponse", "rrsets": records}

    def patch_record_set(
        self,
        project_id: str,
        zone_name: str,
        name: str,
        record_type: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        record = self.get_record_set(project_id, zone_name, name, record_type)
        if "ttl" in payload:
            record["ttl"] = as_int(payload, "ttl")
        if "rrdatas" in payload:
            record["rrdatas"] = payload["rrdatas"]
        self.deps.store.put(
            RECORDS, self._record_key(project_id, zone_name, name, record_type), record
        )
        return record

    def delete_record_set(
        self, project_id: str, zone_name: str, name: str, record_type: str
    ) -> None:
        self.get_record_set(project_id, zone_name, name, record_type)
        self.deps.store.delete(RECORDS, self._record_key(project_id, zone_name, name, record_type))

    # --- changes ------------------------------------------------------------------------

    def create_change(
        self, project_id: str, zone_name: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        """Apply deletions then additions atomically, as the real transactional API does."""
        self.get_zone(project_id, zone_name)
        deletions = [self._build_record(entry) for entry in as_dict_list(payload, "deletions")]
        additions = [self._build_record(entry) for entry in as_dict_list(payload, "additions")]

        for record in deletions:
            key = self._record_key(project_id, zone_name, record["name"], record["type"])
            if self.deps.store.get(RECORDS, key) is None:
                raise NotFound(
                    f"The change deletes {record['name']!r} of type {record['type']!r}, which "
                    "does not exist in the zone."
                )
        for record in additions:
            key = self._record_key(project_id, zone_name, record["name"], record["type"])
            replaced = any(
                entry["name"] == record["name"] and entry["type"] == record["type"]
                for entry in deletions
            )
            if not replaced and self.deps.store.get(RECORDS, key) is not None:
                raise AlreadyExists(
                    f"The record set {record['name']!r} of type {record['type']!r} already "
                    "exists; delete it in the same change to replace it."
                )

        for record in deletions:
            self.deps.store.delete(
                RECORDS, self._record_key(project_id, zone_name, record["name"], record["type"])
            )
        for record in additions:
            self.deps.store.put(
                RECORDS,
                self._record_key(project_id, zone_name, record["name"], record["type"]),
                record,
            )

        change_id = str(len(list(self.deps.store.scan(CHANGES, f"{project_id}/{zone_name}/"))) + 1)
        change = {
            "kind": "dns#change",
            "id": change_id,
            "additions": additions,
            "deletions": deletions,
            "startTime": self.deps.clock.now_rfc3339(),
            "status": "done",
        }
        self.deps.store.put(CHANGES, f"{project_id}/{zone_name}/{change_id}", change)
        return change

    def get_change(self, project_id: str, zone_name: str, change_id: str) -> dict[str, Any]:
        change = self.deps.store.get(CHANGES, f"{project_id}/{zone_name}/{change_id}")
        if change is None:
            raise NotFound(f"The change {change_id!r} does not exist.")
        return change

    def list_changes(self, project_id: str, zone_name: str) -> dict[str, Any]:
        self.get_zone(project_id, zone_name)
        return {
            "kind": "dns#changesListResponse",
            "changes": [
                change for _, change in self.deps.store.scan(CHANGES, f"{project_id}/{zone_name}/")
            ],
        }

    # --- server policies and response policies ------------------------------------------

    def create_policy(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        name = as_str(payload, "name")
        if not name:
            raise InvalidArgument("Field 'name' is required.")
        key = self._key(project_id, name)
        if self.deps.store.get(POLICIES, key) is not None:
            raise AlreadyExists(f"The policy {name!r} already exists.")
        policy = {
            "kind": "dns#policy",
            "name": name,
            "id": numeric_id(f"{project_id}/policy/{name}"),
            "description": as_str(payload, "description"),
            "enableInboundForwarding": bool(payload.get("enableInboundForwarding")),
            "enableLogging": bool(payload.get("enableLogging")),
            "networks": payload.get("networks", []),
            "alternativeNameServerConfig": payload.get("alternativeNameServerConfig", {}),
        }
        self.deps.store.put(POLICIES, key, policy)
        return policy

    def get_policy(self, project_id: str, name: str) -> dict[str, Any]:
        policy = self.deps.store.get(POLICIES, self._key(project_id, name))
        if policy is None:
            raise NotFound(f"The policy {name!r} does not exist.")
        return policy

    def list_policies(self, project_id: str) -> dict[str, Any]:
        return {
            "kind": "dns#policiesListResponse",
            "policies": [policy for _, policy in self.deps.store.scan(POLICIES, f"{project_id}/")],
        }

    def patch_policy(self, project_id: str, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        policy = self.get_policy(project_id, name)
        for field in (
            "description",
            "enableInboundForwarding",
            "enableLogging",
            "networks",
            "alternativeNameServerConfig",
        ):
            if field in payload:
                policy[field] = payload[field]
        self.deps.store.put(POLICIES, self._key(project_id, name), policy)
        return {"policy": policy}

    def delete_policy(self, project_id: str, name: str) -> None:
        self.get_policy(project_id, name)
        self.deps.store.delete(POLICIES, self._key(project_id, name))

    def create_response_policy(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        name = as_str(payload, "responsePolicyName")
        if not name:
            raise InvalidArgument("Field 'responsePolicyName' is required.")
        key = self._key(project_id, name)
        if self.deps.store.get(RESPONSE_POLICIES, key) is not None:
            raise AlreadyExists(f"The response policy {name!r} already exists.")
        policy = {
            "kind": "dns#responsePolicy",
            "responsePolicyName": name,
            "id": numeric_id(f"{project_id}/response/{name}"),
            "description": as_str(payload, "description"),
            "networks": payload.get("networks", []),
            "labels": as_dict(payload, "labels"),
        }
        self.deps.store.put(RESPONSE_POLICIES, key, policy)
        return policy

    def get_response_policy(self, project_id: str, name: str) -> dict[str, Any]:
        policy = self.deps.store.get(RESPONSE_POLICIES, self._key(project_id, name))
        if policy is None:
            raise NotFound(f"The response policy {name!r} does not exist.")
        return policy

    def list_response_policies(self, project_id: str) -> dict[str, Any]:
        return {
            "kind": "dns#responsePoliciesListResponse",
            "responsePolicies": [
                policy for _, policy in self.deps.store.scan(RESPONSE_POLICIES, f"{project_id}/")
            ],
        }

    def delete_response_policy(self, project_id: str, name: str) -> None:
        self.get_response_policy(project_id, name)
        self.deps.store.delete(RESPONSE_POLICIES, self._key(project_id, name))

    def create_response_policy_rule(
        self, project_id: str, policy_name: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self.get_response_policy(project_id, policy_name)
        rule_name = as_str(payload, "ruleName")
        if not rule_name:
            raise InvalidArgument("Field 'ruleName' is required.")
        rule = {
            "kind": "dns#responsePolicyRule",
            "ruleName": rule_name,
            "dnsName": as_str(payload, "dnsName"),
            "localData": as_dict(payload, "localData"),
            "behavior": as_str(payload, "behavior", "BEHAVIOR_UNSPECIFIED"),
        }
        self.deps.store.put(RESPONSE_POLICY_RULES, f"{project_id}/{policy_name}/{rule_name}", rule)
        return rule

    def list_response_policy_rules(self, project_id: str, policy_name: str) -> dict[str, Any]:
        return {
            "kind": "dns#responsePolicyRulesListResponse",
            "responsePolicyRules": [
                rule
                for _, rule in self.deps.store.scan(
                    RESPONSE_POLICY_RULES, f"{project_id}/{policy_name}/"
                )
            ],
        }

    def delete_response_policy_rule(
        self, project_id: str, policy_name: str, rule_name: str
    ) -> None:
        key = f"{project_id}/{policy_name}/{rule_name}"
        if not self.deps.store.delete(RESPONSE_POLICY_RULES, key):
            raise NotFound(f"The response policy rule {rule_name!r} does not exist.")

    # --- helpers ------------------------------------------------------------------------

    def _visibility_config(self, payload: dict[str, Any]) -> dict[str, Any]:
        config = as_dict(payload, "privateVisibilityConfig")
        return {
            "kind": "dns#managedZonePrivateVisibilityConfig",
            "networks": config.get("networks", []),
            "gkeClusters": config.get("gkeClusters", []),
        }

    def _seed_apex_records(self, project_id: str, zone: dict[str, Any]) -> None:
        """Real Cloud DNS creates the apex SOA and NS records with the zone."""
        apex = zone["dnsName"]
        primary = zone["nameServers"][0]
        for record in (
            {
                "kind": "dns#resourceRecordSet",
                "name": apex,
                "type": "NS",
                "ttl": NS_TTL,
                "rrdatas": list(zone["nameServers"]),
            },
            {
                "kind": "dns#resourceRecordSet",
                "name": apex,
                "type": "SOA",
                "ttl": SOA_TTL,
                "rrdatas": [f"{primary} cloud-dns-hostmaster.{apex} 1 21600 3600 259200 300"],
            },
        ):
            self.deps.store.put(
                RECORDS,
                self._record_key(project_id, zone["name"], record["name"], record["type"]),
                record,
            )

    def _build_record(self, payload: dict[str, Any]) -> dict[str, Any]:
        name = as_str(payload, "name")
        record_type = as_str(payload, "type")
        if not name or not record_type:
            raise InvalidArgument("A record set needs both 'name' and 'type'.")
        if not name.endswith("."):
            raise InvalidArgument(
                f"Record set name {name!r} must be fully qualified and end with a dot."
            )
        return {
            "kind": "dns#resourceRecordSet",
            "name": name,
            "type": record_type,
            "ttl": as_int(payload, "ttl", 300),
            "rrdatas": payload.get("rrdatas", []),
        }

    def _key(self, project_id: str, name: str) -> str:
        return f"{project_id}/{name}"

    def _record_key(self, project_id: str, zone_name: str, name: str, record_type: str) -> str:
        return f"{project_id}/{zone_name}/{name}/{record_type}"
