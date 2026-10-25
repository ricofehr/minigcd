"""Cloud Load Balancing, Cloud Armor and Cloud NGFW — all of them Compute Engine.

The S3NS catalog lists these as three products, but there is no separate endpoint for any of
them: ``google_compute_backend_service``, ``google_compute_security_policy`` and
``google_compute_network_firewall_policy`` all send traffic to ``compute/v1``. So they live
here, as a mixin composed into :class:`~minis3ns.application.services.compute.ComputeService`,
which keeps ``compute.py`` reviewable without inventing an API nobody calls.

The restriction that matters is **regional only**. Cloud de Confiance is a single region, so
global backend services, URL maps, target proxies and forwarding rules do not exist — and that
is precisely the shape a load-balancing config copied from a Google Cloud tutorial has. The
global routes are registered anyway, so that config fails locally with an explanation instead
of a 404.

- https://documentation.s3ns.fr/load-balancing/docs/tpc-differences
- https://documentation.s3ns.fr/armor/docs/tpc-differences
- https://documentation.s3ns.fr/firewall/docs/tpc-differences
"""

from __future__ import annotations

from typing import Any, Callable

from ...domain.errors import AlreadyExists, FailedPrecondition, InvalidArgument, NotFound
from ...domain.names import numeric_id, short_name, synthetic_address, validate_gce_name
from ...domain.operation import OperationScope
from ..payload import as_dict, as_dict_list, as_int, as_list, as_str
from .base import ServiceDeps

HEALTH_CHECKS = "gce_health_checks"
BACKEND_SERVICES = "gce_backend_services"
URL_MAPS = "gce_url_maps"
TARGET_HTTP_PROXIES = "gce_target_http_proxies"
TARGET_HTTPS_PROXIES = "gce_target_https_proxies"
TARGET_TCP_PROXIES = "gce_target_tcp_proxies"
FORWARDING_RULES = "gce_forwarding_rules"
SSL_CERTIFICATES = "gce_ssl_certificates"
TARGET_POOLS = "gce_target_pools"
SECURITY_POLICIES = "gce_security_policies"
FIREWALL_POLICIES = "gce_network_firewall_policies"

DEFAULT_RULE_PRIORITY = 2147483647
"""Cloud Armor's catch-all rule, created with every policy and not removable."""

INTERNAL_LB_PREFIX = "10.200"
EXTERNAL_LB_PREFIX = "34.140"


class LoadBalancingMixin:
    """Load balancing, Cloud Armor and Cloud NGFW resources.

    Depends on the helpers ``ComputeService`` already provides — ``_require_region``,
    ``_link``, ``_operation`` and ``_scan`` — the same way ``IamPolicyMixin`` depends on
    ``deps``.
    """

    deps: ServiceDeps

    _require_region: Callable[[str], None]
    _link: Callable[..., str]
    _operation: Callable[..., dict[str, Any]]

    # --- health checks ------------------------------------------------------------------

    def insert_health_check(
        self, project_id: str, region: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        def build(name: str) -> dict[str, Any]:
            check_type = as_str(payload, "type", "TCP").upper()
            check = {
                "kind": "compute#healthCheck",
                "name": name,
                "description": as_str(payload, "description"),
                "type": check_type,
                "checkIntervalSec": as_int(payload, "checkIntervalSec", 5),
                "timeoutSec": as_int(payload, "timeoutSec", 5),
                "healthyThreshold": as_int(payload, "healthyThreshold", 2),
                "unhealthyThreshold": as_int(payload, "unhealthyThreshold", 2),
                "logConfig": {"enable": bool(as_dict(payload, "logConfig").get("enable"))},
            }
            field = f"{check_type.lower()}HealthCheck"
            options = as_dict(payload, field)
            check[field] = {
                "port": as_int(options, "port", 80 if check_type != "TCP" else 443),
                "proxyHeader": as_str(options, "proxyHeader", "NONE"),
                **(
                    {"requestPath": as_str(options, "requestPath", "/")}
                    if check_type in ("HTTP", "HTTPS")
                    else {}
                ),
            }
            return check

        return self._insert_regional(
            HEALTH_CHECKS, "healthChecks", project_id, region, payload, build
        )

    def get_health_check(self, project_id: str, region: str, name: str) -> dict[str, Any]:
        return self._get_regional(HEALTH_CHECKS, "health check", project_id, region, name)

    def list_health_checks(self, project_id: str, region: str) -> list[dict[str, Any]]:
        return self._list_regional(HEALTH_CHECKS, project_id, region)

    def delete_health_check(self, project_id: str, region: str, name: str) -> dict[str, Any]:
        return self._delete_regional(HEALTH_CHECKS, "healthChecks", project_id, region, name)

    # --- backend services ---------------------------------------------------------------

    def insert_backend_service(
        self, project_id: str, region: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self.deps.parity.check_backend_service_payload(payload)

        def build(name: str) -> dict[str, Any]:
            return {
                "kind": "compute#backendService",
                "name": name,
                "description": as_str(payload, "description"),
                "loadBalancingScheme": as_str(payload, "loadBalancingScheme", "INTERNAL_MANAGED"),
                "protocol": as_str(payload, "protocol", "HTTP"),
                "portName": as_str(payload, "portName", "http"),
                "port": as_int(payload, "port", 80),
                "timeoutSec": as_int(payload, "timeoutSec", 30),
                "healthChecks": as_list(payload, "healthChecks"),
                "backends": as_dict_list(payload, "backends"),
                "sessionAffinity": as_str(payload, "sessionAffinity", "NONE"),
                "affinityCookieTtlSec": as_int(payload, "affinityCookieTtlSec", 0),
                "connectionDraining": {
                    "drainingTimeoutSec": as_int(
                        as_dict(payload, "connectionDraining"), "drainingTimeoutSec", 300
                    )
                },
                # Not defaulted: the provider treats a localityLbPolicy it did not ask for as
                # drift, and the real API only sets one for the schemes that support it.
                **(
                    {"localityLbPolicy": as_str(payload, "localityLbPolicy")}
                    if payload.get("localityLbPolicy")
                    else {}
                ),
                "securityPolicy": as_str(payload, "securityPolicy"),
                "enableCDN": False,
                "logConfig": _backend_log_config(as_dict(payload, "logConfig")),
            }

        return self._insert_regional(
            BACKEND_SERVICES, "backendServices", project_id, region, payload, build
        )

    def get_backend_service(self, project_id: str, region: str, name: str) -> dict[str, Any]:
        return self._get_regional(BACKEND_SERVICES, "backend service", project_id, region, name)

    def list_backend_services(self, project_id: str, region: str) -> list[dict[str, Any]]:
        return self._list_regional(BACKEND_SERVICES, project_id, region)

    def patch_backend_service(
        self, project_id: str, region: str, name: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self.deps.parity.check_backend_service_payload(payload)
        service = self.get_backend_service(project_id, region, name)
        for field in (
            "description",
            "protocol",
            "timeoutSec",
            "healthChecks",
            "backends",
            "sessionAffinity",
            "securityPolicy",
            "localityLbPolicy",
        ):
            if field in payload:
                service[field] = payload[field]
        # Normalised rather than copied, so turning logging on after the fact lands the same
        # shape the insert would have — otherwise the patch reads back unchanged for ever.
        if "logConfig" in payload:
            service["logConfig"] = _backend_log_config(as_dict(payload, "logConfig"))
        return self._store_and_operate(
            BACKEND_SERVICES, "backendServices", project_id, region, service, "patch"
        )

    def delete_backend_service(self, project_id: str, region: str, name: str) -> dict[str, Any]:
        return self._delete_regional(BACKEND_SERVICES, "backendServices", project_id, region, name)

    def set_backend_service_security_policy(
        self, project_id: str, region: str, name: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        """``setSecurityPolicy`` is how Cloud Armor is attached to a load balancer.

        Provider 8.x sends the proto field name, ``security_policy``, which Compute Engine's
        JSON parser accepts as readily as ``securityPolicy``. Reading only the camelCase name
        stored an empty policy, and every plan then wanted to attach it again.
        """
        service = self.get_backend_service(project_id, region, name)
        service["securityPolicy"] = as_str(payload, "securityPolicy") or as_str(
            payload, "security_policy"
        )
        return self._store_and_operate(
            BACKEND_SERVICES, "backendServices", project_id, region, service, "setSecurityPolicy"
        )

    # --- URL maps and target proxies ----------------------------------------------------

    def insert_url_map(
        self, project_id: str, region: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        def build(name: str) -> dict[str, Any]:
            return {
                "kind": "compute#urlMap",
                "name": name,
                "description": as_str(payload, "description"),
                "defaultService": as_str(payload, "defaultService"),
                "hostRules": as_dict_list(payload, "hostRules"),
                "pathMatchers": as_dict_list(payload, "pathMatchers"),
                "tests": as_dict_list(payload, "tests"),
                "fingerprint": self.deps.ids.next_id()[:11],
            }

        return self._insert_regional(URL_MAPS, "urlMaps", project_id, region, payload, build)

    def get_url_map(self, project_id: str, region: str, name: str) -> dict[str, Any]:
        return self._get_regional(URL_MAPS, "URL map", project_id, region, name)

    def list_url_maps(self, project_id: str, region: str) -> list[dict[str, Any]]:
        return self._list_regional(URL_MAPS, project_id, region)

    def patch_url_map(
        self, project_id: str, region: str, name: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        url_map = self.get_url_map(project_id, region, name)
        for field in ("description", "defaultService", "hostRules", "pathMatchers"):
            if field in payload:
                url_map[field] = payload[field]
        return self._store_and_operate(URL_MAPS, "urlMaps", project_id, region, url_map, "patch")

    def delete_url_map(self, project_id: str, region: str, name: str) -> dict[str, Any]:
        return self._delete_regional(URL_MAPS, "urlMaps", project_id, region, name)

    def insert_target_http_proxy(
        self, project_id: str, region: str, payload: dict[str, Any], secure: bool = False
    ) -> dict[str, Any]:
        collection = TARGET_HTTPS_PROXIES if secure else TARGET_HTTP_PROXIES
        path = "targetHttpsProxies" if secure else "targetHttpProxies"

        def build(name: str) -> dict[str, Any]:
            proxy = {
                "kind": f"compute#{path[:-3]}y",
                "name": name,
                "description": as_str(payload, "description"),
                "urlMap": as_str(payload, "urlMap"),
                "proxyBind": False,
            }
            if secure:
                proxy["sslCertificates"] = as_list(payload, "sslCertificates")
            return proxy

        return self._insert_regional(collection, path, project_id, region, payload, build)

    def get_target_http_proxy(
        self, project_id: str, region: str, name: str, secure: bool = False
    ) -> dict[str, Any]:
        collection = TARGET_HTTPS_PROXIES if secure else TARGET_HTTP_PROXIES
        return self._get_regional(collection, "target proxy", project_id, region, name)

    def list_target_http_proxies(
        self, project_id: str, region: str, secure: bool = False
    ) -> list[dict[str, Any]]:
        return self._list_regional(
            TARGET_HTTPS_PROXIES if secure else TARGET_HTTP_PROXIES, project_id, region
        )

    def delete_target_http_proxy(
        self, project_id: str, region: str, name: str, secure: bool = False
    ) -> dict[str, Any]:
        collection = TARGET_HTTPS_PROXIES if secure else TARGET_HTTP_PROXIES
        path = "targetHttpsProxies" if secure else "targetHttpProxies"
        return self._delete_regional(collection, path, project_id, region, name)

    def insert_target_tcp_proxy(
        self, project_id: str, region: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        def build(name: str) -> dict[str, Any]:
            return {
                "kind": "compute#targetTcpProxy",
                "name": name,
                "description": as_str(payload, "description"),
                "service": as_str(payload, "service"),
                "proxyHeader": as_str(payload, "proxyHeader", "NONE"),
                "proxyBind": False,
            }

        return self._insert_regional(
            TARGET_TCP_PROXIES, "targetTcpProxies", project_id, region, payload, build
        )

    def get_target_tcp_proxy(self, project_id: str, region: str, name: str) -> dict[str, Any]:
        return self._get_regional(TARGET_TCP_PROXIES, "target TCP proxy", project_id, region, name)

    def list_target_tcp_proxies(self, project_id: str, region: str) -> list[dict[str, Any]]:
        return self._list_regional(TARGET_TCP_PROXIES, project_id, region)

    def delete_target_tcp_proxy(self, project_id: str, region: str, name: str) -> dict[str, Any]:
        return self._delete_regional(
            TARGET_TCP_PROXIES, "targetTcpProxies", project_id, region, name
        )

    # --- SSL certificates ---------------------------------------------------------------

    def insert_ssl_certificate(
        self, project_id: str, region: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self.deps.parity.check_managed_certificate(payload)

        def build(name: str) -> dict[str, Any]:
            return {
                "kind": "compute#sslCertificate",
                "name": name,
                "description": as_str(payload, "description"),
                "type": "SELF_MANAGED",
                # The private key is accepted and discarded: echoing it back would put key
                # material in every list response, and the real API does not return it either.
                "certificate": as_str(payload, "certificate"),
                "expireTime": self.deps.clock.rfc3339_in(365 * 24 * 3600),
            }

        return self._insert_regional(
            SSL_CERTIFICATES, "sslCertificates", project_id, region, payload, build
        )

    def get_ssl_certificate(self, project_id: str, region: str, name: str) -> dict[str, Any]:
        return self._get_regional(SSL_CERTIFICATES, "SSL certificate", project_id, region, name)

    def list_ssl_certificates(self, project_id: str, region: str) -> list[dict[str, Any]]:
        return self._list_regional(SSL_CERTIFICATES, project_id, region)

    def delete_ssl_certificate(self, project_id: str, region: str, name: str) -> dict[str, Any]:
        return self._delete_regional(SSL_CERTIFICATES, "sslCertificates", project_id, region, name)

    # --- forwarding rules and target pools ----------------------------------------------

    def insert_forwarding_rule(
        self, project_id: str, region: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self.deps.parity.check_network_tier(as_str(payload, "networkTier") or None)
        scheme = as_str(payload, "loadBalancingScheme", "INTERNAL_MANAGED").upper()

        def build(name: str) -> dict[str, Any]:
            prefix = INTERNAL_LB_PREFIX if scheme.startswith("INTERNAL") else EXTERNAL_LB_PREFIX
            return {
                "kind": "compute#forwardingRule",
                "name": name,
                "description": as_str(payload, "description"),
                "IPAddress": as_str(payload, "IPAddress")
                or synthetic_address(prefix, f"{project_id}/{region}/{name}"),
                "IPProtocol": as_str(payload, "IPProtocol", "TCP"),
                "loadBalancingScheme": scheme,
                "networkTier": "PREMIUM",
                "portRange": as_str(payload, "portRange"),
                "ports": as_list(payload, "ports"),
                "allPorts": bool(payload.get("allPorts")),
                "target": as_str(payload, "target"),
                "backendService": as_str(payload, "backendService"),
                "network": as_str(payload, "network"),
                "subnetwork": as_str(payload, "subnetwork"),
                "labelFingerprint": self.deps.ids.next_id()[:11],
            }

        return self._insert_regional(
            FORWARDING_RULES, "forwardingRules", project_id, region, payload, build
        )

    def get_forwarding_rule(self, project_id: str, region: str, name: str) -> dict[str, Any]:
        return self._get_regional(FORWARDING_RULES, "forwarding rule", project_id, region, name)

    def list_forwarding_rules(self, project_id: str, region: str) -> list[dict[str, Any]]:
        return self._list_regional(FORWARDING_RULES, project_id, region)

    def delete_forwarding_rule(self, project_id: str, region: str, name: str) -> dict[str, Any]:
        return self._delete_regional(FORWARDING_RULES, "forwardingRules", project_id, region, name)

    def insert_target_pool(
        self, project_id: str, region: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        def build(name: str) -> dict[str, Any]:
            return {
                "kind": "compute#targetPool",
                "name": name,
                "description": as_str(payload, "description"),
                "instances": as_list(payload, "instances"),
                "healthChecks": as_list(payload, "healthChecks"),
                "sessionAffinity": as_str(payload, "sessionAffinity", "NONE"),
                "failoverRatio": payload.get("failoverRatio", 0),
            }

        return self._insert_regional(
            TARGET_POOLS, "targetPools", project_id, region, payload, build
        )

    def get_target_pool(self, project_id: str, region: str, name: str) -> dict[str, Any]:
        return self._get_regional(TARGET_POOLS, "target pool", project_id, region, name)

    def list_target_pools(self, project_id: str, region: str) -> list[dict[str, Any]]:
        return self._list_regional(TARGET_POOLS, project_id, region)

    def delete_target_pool(self, project_id: str, region: str, name: str) -> dict[str, Any]:
        return self._delete_regional(TARGET_POOLS, "targetPools", project_id, region, name)

    # --- Cloud Armor --------------------------------------------------------------------

    def insert_security_policy(
        self, project_id: str, region: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self.deps.parity.check_security_policy(payload)

        def build(name: str) -> dict[str, Any]:
            rules = as_dict_list(payload, "rules") or [_default_armor_rule()]
            policy = {
                "kind": "compute#securityPolicy",
                "name": name,
                "description": as_str(payload, "description"),
                "rules": [_normalise_armor_rule(rule) for rule in rules],
                "fingerprint": self.deps.ids.next_id()[:11],
            }
            # Echoed only when set: an unrequested 'type' forces the provider to replace the
            # policy on every plan.
            if payload.get("type"):
                policy["type"] = as_str(payload, "type")
            return policy

        return self._insert_regional(
            SECURITY_POLICIES, "securityPolicies", project_id, region, payload, build
        )

    def get_security_policy(self, project_id: str, region: str, name: str) -> dict[str, Any]:
        return self._get_regional(SECURITY_POLICIES, "security policy", project_id, region, name)

    def list_security_policies(self, project_id: str, region: str) -> list[dict[str, Any]]:
        return self._list_regional(SECURITY_POLICIES, project_id, region)

    def patch_security_policy(
        self, project_id: str, region: str, name: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self.deps.parity.check_security_policy(payload)
        policy = self.get_security_policy(project_id, region, name)
        if "description" in payload:
            policy["description"] = as_str(payload, "description")
        if "rules" in payload:
            policy["rules"] = [
                _normalise_armor_rule(rule) for rule in as_dict_list(payload, "rules")
            ]
        return self._store_and_operate(
            SECURITY_POLICIES, "securityPolicies", project_id, region, policy, "patch"
        )

    def delete_security_policy(self, project_id: str, region: str, name: str) -> dict[str, Any]:
        return self._delete_regional(
            SECURITY_POLICIES, "securityPolicies", project_id, region, name
        )

    def add_security_policy_rule(
        self, project_id: str, region: str, name: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self.deps.parity.check_security_policy_rule(payload)
        policy = self.get_security_policy(project_id, region, name)
        rule = _normalise_armor_rule(payload)
        if any(entry["priority"] == rule["priority"] for entry in policy["rules"]):
            raise AlreadyExists(
                f"The security policy {name!r} already has a rule at priority "
                f"{rule['priority']}."
            )
        policy["rules"] = sorted([*policy["rules"], rule], key=lambda entry: entry["priority"])
        return self._store_and_operate(
            SECURITY_POLICIES, "securityPolicies", project_id, region, policy, "addRule"
        )

    def patch_security_policy_rule(
        self, project_id: str, region: str, name: str, priority: int, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self.deps.parity.check_security_policy_rule(payload)
        policy = self.get_security_policy(project_id, region, name)
        rule = _find_rule(policy, priority, name)
        rule.update(_normalise_armor_rule({**rule, **payload, "priority": priority}))
        return self._store_and_operate(
            SECURITY_POLICIES, "securityPolicies", project_id, region, policy, "patchRule"
        )

    def get_security_policy_rule(
        self, project_id: str, region: str, name: str, priority: int
    ) -> dict[str, Any]:
        return _find_rule(self.get_security_policy(project_id, region, name), priority, name)

    def remove_security_policy_rule(
        self, project_id: str, region: str, name: str, priority: int
    ) -> dict[str, Any]:
        policy = self.get_security_policy(project_id, region, name)
        if priority == DEFAULT_RULE_PRIORITY:
            raise FailedPrecondition(
                "The default rule at priority 2147483647 cannot be removed from a Cloud Armor "
                "security policy."
            )
        _find_rule(policy, priority, name)
        policy["rules"] = [rule for rule in policy["rules"] if rule["priority"] != priority]
        return self._store_and_operate(
            SECURITY_POLICIES, "securityPolicies", project_id, region, policy, "removeRule"
        )

    # --- Cloud NGFW ---------------------------------------------------------------------

    def insert_firewall_policy(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Network firewall policies are a global resource, which here means region-wide."""
        name = as_str(payload, "name")
        if not name:
            raise InvalidArgument("Field 'name' is required.")
        validate_gce_name("firewall policy", name)
        key = f"{project_id}/{name}"
        if self.deps.store.get(FIREWALL_POLICIES, key) is not None:
            raise AlreadyExists(f"The firewall policy {name!r} already exists.")
        policy = {
            "kind": "compute#firewallPolicy",
            "name": name,
            "description": as_str(payload, "description"),
            "shortName": as_str(payload, "shortName", name),
            "id": numeric_id(key),
            "rules": [],
            "associations": [],
            "ruleTupleCount": 0,
            "fingerprint": self.deps.ids.next_id()[:11],
            "creationTimestamp": self.deps.clock.now_rfc3339(),
            "selfLink": self._link(project_id, f"global/networkFirewallPolicies/{name}"),
        }
        self.deps.store.put(FIREWALL_POLICIES, key, policy)
        return self._operation(project_id, "insert", policy["selfLink"], OperationScope.GLOBAL)

    def get_firewall_policy(self, project_id: str, name: str) -> dict[str, Any]:
        policy = self.deps.store.get(FIREWALL_POLICIES, f"{project_id}/{name}")
        if policy is None:
            raise NotFound(f"The resource 'networkFirewallPolicies/{name}' was not found")
        return policy

    def list_firewall_policies(self, project_id: str) -> list[dict[str, Any]]:
        return [policy for _, policy in self.deps.store.scan(FIREWALL_POLICIES, f"{project_id}/")]

    def delete_firewall_policy(self, project_id: str, name: str) -> dict[str, Any]:
        policy = self.get_firewall_policy(project_id, name)
        self.deps.store.delete(FIREWALL_POLICIES, f"{project_id}/{name}")
        return self._operation(project_id, "delete", policy["selfLink"], OperationScope.GLOBAL)

    def add_firewall_policy_rule(
        self, project_id: str, name: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self.deps.parity.check_firewall_policy_rule(payload)
        policy = self.get_firewall_policy(project_id, name)
        rule = _normalise_firewall_rule(payload)
        if any(
            entry["priority"] == rule["priority"] and entry["direction"] == rule["direction"]
            for entry in policy["rules"]
        ):
            raise AlreadyExists(
                f"The firewall policy {name!r} already has a {rule['direction']} rule at "
                f"priority {rule['priority']}."
            )
        policy["rules"] = sorted([*policy["rules"], rule], key=lambda entry: entry["priority"])
        policy["ruleTupleCount"] = len(policy["rules"])
        self.deps.store.put(FIREWALL_POLICIES, f"{project_id}/{name}", policy)
        return self._operation(project_id, "addRule", policy["selfLink"], OperationScope.GLOBAL)

    def get_firewall_policy_rule(self, project_id: str, name: str, priority: int) -> dict[str, Any]:
        policy = self.get_firewall_policy(project_id, name)
        return _find_rule(policy, priority, name)

    def remove_firewall_policy_rule(
        self, project_id: str, name: str, priority: int
    ) -> dict[str, Any]:
        policy = self.get_firewall_policy(project_id, name)
        _find_rule(policy, priority, name)
        policy["rules"] = [rule for rule in policy["rules"] if rule["priority"] != priority]
        policy["ruleTupleCount"] = len(policy["rules"])
        self.deps.store.put(FIREWALL_POLICIES, f"{project_id}/{name}", policy)
        return self._operation(project_id, "removeRule", policy["selfLink"], OperationScope.GLOBAL)

    def add_firewall_policy_association(
        self, project_id: str, name: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        policy = self.get_firewall_policy(project_id, name)
        association = {
            "name": as_str(payload, "name", short_name(as_str(payload, "attachmentTarget"))),
            "attachmentTarget": as_str(payload, "attachmentTarget"),
            "firewallPolicyId": policy["id"],
        }
        policy["associations"] = [
            entry for entry in policy["associations"] if entry["name"] != association["name"]
        ] + [association]
        self.deps.store.put(FIREWALL_POLICIES, f"{project_id}/{name}", policy)
        return self._operation(
            project_id, "addAssociation", policy["selfLink"], OperationScope.GLOBAL
        )

    # --- shared regional plumbing --------------------------------------------------------

    def reject_global(self, kind: str) -> None:
        """Registered global LB routes land here so the failure explains itself."""
        self.deps.parity.check_regional_scope(kind, "global")

    def _insert_regional(
        self,
        collection: str,
        path: str,
        project_id: str,
        region: str,
        payload: dict[str, Any],
        build: Callable[[str], dict[str, Any]],
    ) -> dict[str, Any]:
        self._require_region(region)
        name = as_str(payload, "name")
        if not name:
            raise InvalidArgument("Field 'name' is required.")
        validate_gce_name("resource", name)
        key = f"{project_id}/{region}/{name}"
        if self.deps.store.get(collection, key) is not None:
            raise AlreadyExists(f"The resource '{path}/{name}' already exists")
        resource = build(name)
        resource.update(
            {
                "id": numeric_id(key),
                "creationTimestamp": self.deps.clock.now_rfc3339(),
                # Security policies are the one family whose provider resource compares
                # 'region' literally instead of by trailing segment, so a self-link there is
                # read back as a change on every plan.
                "region": (
                    region
                    if path == "securityPolicies"
                    else self._link(project_id, f"regions/{region}")
                ),
                "selfLink": self._link(project_id, f"regions/{region}/{path}/{name}"),
            }
        )
        self.deps.store.put(collection, key, resource)
        return self._operation(
            project_id, "insert", resource["selfLink"], OperationScope.REGIONAL, region
        )

    def _get_regional(
        self, collection: str, label: str, project_id: str, region: str, name: str
    ) -> dict[str, Any]:
        self._require_region(region)
        resource = self.deps.store.get(collection, f"{project_id}/{region}/{name}")
        if resource is None:
            raise NotFound(f"The {label} {name!r} was not found in {region!r}.")
        return resource

    def _list_regional(self, collection: str, project_id: str, region: str) -> list[dict[str, Any]]:
        self._require_region(region)
        return [
            resource for _, resource in self.deps.store.scan(collection, f"{project_id}/{region}/")
        ]

    def _delete_regional(
        self, collection: str, path: str, project_id: str, region: str, name: str
    ) -> dict[str, Any]:
        resource = self._get_regional(collection, path, project_id, region, name)
        self.deps.store.delete(collection, f"{project_id}/{region}/{name}")
        return self._operation(
            project_id, "delete", resource["selfLink"], OperationScope.REGIONAL, region
        )

    def _store_and_operate(
        self,
        collection: str,
        path: str,
        project_id: str,
        region: str,
        resource: dict[str, Any],
        operation_type: str,
    ) -> dict[str, Any]:
        del path
        self.deps.store.put(collection, f"{project_id}/{region}/{resource['name']}", resource)
        return self._operation(
            project_id,
            operation_type,
            resource["selfLink"],
            OperationScope.REGIONAL,
            region,
        )


def _default_armor_rule() -> dict[str, Any]:
    """Every Cloud Armor policy is created with a catch-all allow at the lowest priority."""
    return {
        "priority": DEFAULT_RULE_PRIORITY,
        "action": "allow",
        "description": "default rule",
        "match": {
            "versionedExpr": "SRC_IPS_V1",
            "config": {"srcIpRanges": ["*"]},
        },
    }


def _normalise_armor_rule(rule: dict[str, Any]) -> dict[str, Any]:
    normalised = {
        "kind": "compute#securityPolicyRule",
        "priority": as_int(rule, "priority"),
        "action": as_str(rule, "action", "allow"),
        "description": as_str(rule, "description"),
        "match": as_dict(rule, "match"),
        "preview": bool(rule.get("preview")),
    }
    # Only on the rules that carry one: the real API omits it elsewhere, and echoing an empty
    # block back is drift on every other rule in the policy.
    if rule.get("rateLimitOptions"):
        normalised["rateLimitOptions"] = _rate_limit_options(as_dict(rule, "rateLimitOptions"))
    return normalised


def _rate_limit_options(options: dict[str, Any]) -> dict[str, Any]:
    """Rate limiting is the part of Cloud Armor that Cloud de Confiance does sell.

    Adaptive Protection, bot management and reCAPTCHA actions are Enterprise-tier and refused
    by the parity rules; throttling by client is not.
    """
    threshold = as_dict(options, "rateLimitThreshold")
    normalised = {
        "conformAction": as_str(options, "conformAction", "allow"),
        "exceedAction": as_str(options, "exceedAction", "deny(429)"),
        "enforceOnKey": as_str(options, "enforceOnKey", "ALL"),
        "rateLimitThreshold": {
            "count": as_int(threshold, "count"),
            "intervalSec": as_int(threshold, "intervalSec"),
        },
    }
    if options.get("banDurationSec"):
        normalised["banDurationSec"] = as_int(options, "banDurationSec")
    if options.get("banThreshold"):
        ban = as_dict(options, "banThreshold")
        normalised["banThreshold"] = {
            "count": as_int(ban, "count"),
            "intervalSec": as_int(ban, "intervalSec"),
        }
    return normalised


def _backend_log_config(config: dict[str, Any]) -> dict[str, Any]:
    """Request logging on a backend service. Off unless asked for, as the real API leaves it."""
    enabled = bool(config.get("enable"))
    return {
        "enable": enabled,
        "sampleRate": config.get("sampleRate", 1.0) if enabled else 0,
    }


def _normalise_firewall_rule(rule: dict[str, Any]) -> dict[str, Any]:
    return {
        "kind": "compute#firewallPolicyRule",
        "priority": as_int(rule, "priority"),
        "action": as_str(rule, "action", "allow"),
        "direction": as_str(rule, "direction", "INGRESS").upper(),
        "description": as_str(rule, "description"),
        "match": as_dict(rule, "match"),
        "targetSecureTags": as_dict_list(rule, "targetSecureTags"),
        "targetServiceAccounts": as_list(rule, "targetServiceAccounts"),
        "enableLogging": bool(rule.get("enableLogging")),
        "disabled": bool(rule.get("disabled")),
        "ruleTupleCount": 1,
    }


def _find_rule(policy: dict[str, Any], priority: int, name: str) -> dict[str, Any]:
    for rule in policy["rules"]:
        if rule["priority"] == priority:
            return rule
    raise NotFound(f"The policy {name!r} has no rule at priority {priority}.")
