"""Load balancing, Cloud Armor and Cloud NGFW routes, registered onto the compute router.

Eight resource families share one CRUD shape, so they are registered from a table rather than
written out eight times. The global variants are registered too — and refuse — because a
load-balancing config copied from Google Cloud reaches for them first, and a parity error
naming the restriction is far more useful than a 404.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable

from starlette.requests import Request
from starlette.responses import Response

from ..envelope import json_response
from ..router import Router, read_json

if TYPE_CHECKING:
    from ....context import Context

BASE = "/compute/v1/projects/{project}"
REGIONAL = f"{BASE}/regions/{{region}}"
GLOBAL = f"{BASE}/global"

GLOBAL_ONLY_ON_GOOGLE_CLOUD = (
    ("backendServices", "backend services"),
    ("urlMaps", "URL maps"),
    ("targetHttpProxies", "target HTTP proxies"),
    ("targetHttpsProxies", "target HTTPS proxies"),
    ("targetTcpProxies", "target TCP proxies"),
    ("forwardingRules", "forwarding rules"),
    ("healthChecks", "health checks"),
    ("sslCertificates", "SSL certificates"),
    ("securityPolicies", "security policies"),
)


def register(router: Router, context: "Context") -> None:
    service = context.compute

    _register_regional(
        router,
        "healthChecks",
        insert=service.insert_health_check,
        get=service.get_health_check,
        list_=service.list_health_checks,
        delete=service.delete_health_check,
        kind="compute#healthCheckList",
    )
    _register_regional(
        router,
        "backendServices",
        insert=service.insert_backend_service,
        get=service.get_backend_service,
        list_=service.list_backend_services,
        delete=service.delete_backend_service,
        patch=service.patch_backend_service,
        kind="compute#backendServiceList",
    )
    _register_regional(
        router,
        "urlMaps",
        insert=service.insert_url_map,
        get=service.get_url_map,
        list_=service.list_url_maps,
        delete=service.delete_url_map,
        patch=service.patch_url_map,
        kind="compute#urlMapList",
    )
    _register_regional(
        router,
        "targetTcpProxies",
        insert=service.insert_target_tcp_proxy,
        get=service.get_target_tcp_proxy,
        list_=service.list_target_tcp_proxies,
        delete=service.delete_target_tcp_proxy,
        kind="compute#targetTcpProxyList",
    )
    _register_regional(
        router,
        "sslCertificates",
        insert=service.insert_ssl_certificate,
        get=service.get_ssl_certificate,
        list_=service.list_ssl_certificates,
        delete=service.delete_ssl_certificate,
        kind="compute#sslCertificateList",
    )
    _register_regional(
        router,
        "forwardingRules",
        insert=service.insert_forwarding_rule,
        get=service.get_forwarding_rule,
        list_=service.list_forwarding_rules,
        delete=service.delete_forwarding_rule,
        kind="compute#forwardingRuleList",
    )
    _register_regional(
        router,
        "targetPools",
        insert=service.insert_target_pool,
        get=service.get_target_pool,
        list_=service.list_target_pools,
        delete=service.delete_target_pool,
        kind="compute#targetPoolList",
    )

    # The two proxy families differ only by a flag, so they cannot come from the table.
    for path, secure in (("targetHttpProxies", False), ("targetHttpsProxies", True)):
        _register_http_proxy(router, service, path, secure)

    _register_security_policy_rules(router, service)
    _register_regional(
        router,
        "securityPolicies",
        insert=service.insert_security_policy,
        get=service.get_security_policy,
        list_=service.list_security_policies,
        delete=service.delete_security_policy,
        patch=service.patch_security_policy,
        kind="compute#securityPolicyList",
    )

    _register_firewall_policies(router, service)

    for path, label in GLOBAL_ONLY_ON_GOOGLE_CLOUD:
        _register_global_refusal(router, service, path, label)


def _register_regional(
    router: Router,
    path: str,
    *,
    insert: Callable[..., dict[str, Any]],
    get: Callable[..., dict[str, Any]],
    list_: Callable[..., list[dict[str, Any]]],
    delete: Callable[..., dict[str, Any]],
    kind: str,
    patch: Callable[..., dict[str, Any]] | None = None,
) -> None:
    """Register insert/get/list/delete (and optionally patch) for one regional collection."""
    collection = f"{REGIONAL}/{path}"

    async def insert_handler(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(insert(params["project"], params["region"], body))

    async def list_handler(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(_list(kind, list_(params["project"], params["region"])))

    async def get_handler(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(get(params["project"], params["region"], params["name"]))

    async def delete_handler(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(delete(params["project"], params["region"], params["name"]))

    router.add("POST", collection, insert_handler)
    router.add("GET", collection, list_handler)
    router.add("GET", f"{collection}/{{name}}", get_handler)
    router.add("DELETE", f"{collection}/{{name}}", delete_handler)

    if patch is not None:

        async def patch_handler(request: Request, params: dict[str, str]) -> Response:
            body = await read_json(request)
            return json_response(patch(params["project"], params["region"], params["name"], body))

        router.add("PATCH", f"{collection}/{{name}}", patch_handler)


def _register_http_proxy(router: Router, service: Any, path: str, secure: bool) -> None:
    collection = f"{REGIONAL}/{path}"

    async def insert_handler(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.insert_target_http_proxy(params["project"], params["region"], body, secure)
        )

    async def list_handler(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            _list(
                f"compute#{path[:-3]}yList",
                service.list_target_http_proxies(params["project"], params["region"], secure),
            )
        )

    async def get_handler(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.get_target_http_proxy(
                params["project"], params["region"], params["name"], secure
            )
        )

    async def delete_handler(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.delete_target_http_proxy(
                params["project"], params["region"], params["name"], secure
            )
        )

    router.add("POST", collection, insert_handler)
    router.add("GET", collection, list_handler)
    router.add("GET", f"{collection}/{{name}}", get_handler)
    router.add("DELETE", f"{collection}/{{name}}", delete_handler)


def _register_security_policy_rules(router: Router, service: Any) -> None:
    """Cloud Armor rules, plus ``setSecurityPolicy``, which attaches a policy to a backend.

    Registered before the plain ``securityPolicies/{name}`` routes so the custom-method
    suffixes are not swallowed by ``{name}``.
    """
    policy = f"{REGIONAL}/securityPolicies/{{name}}"

    @router.post(f"{REGIONAL}/backendServices/{{name}}/setSecurityPolicy")
    async def set_security_policy(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.set_backend_service_security_policy(
                params["project"], params["region"], params["name"], body
            )
        )

    @router.post(f"{policy}/addRule")
    async def add_rule(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.add_security_policy_rule(
                params["project"], params["region"], params["name"], body
            )
        )

    @router.post(f"{policy}/patchRule")
    async def patch_rule(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.patch_security_policy_rule(
                params["project"],
                params["region"],
                params["name"],
                _priority(request),
                body,
            )
        )

    @router.get(f"{policy}/getRule")
    async def get_rule(request: Request, params: dict[str, str]) -> Response:
        return json_response(
            service.get_security_policy_rule(
                params["project"], params["region"], params["name"], _priority(request)
            )
        )

    @router.post(f"{policy}/removeRule")
    async def remove_rule(request: Request, params: dict[str, str]) -> Response:
        return json_response(
            service.remove_security_policy_rule(
                params["project"], params["region"], params["name"], _priority(request)
            )
        )


def _register_firewall_policies(router: Router, service: Any) -> None:
    """Cloud NGFW. Network firewall policies are global, which here means region-wide."""
    policy = f"{GLOBAL}/networkFirewallPolicies/{{name}}"

    @router.post(f"{policy}/addRule")
    async def add_rule(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.add_firewall_policy_rule(params["project"], params["name"], body)
        )

    @router.get(f"{policy}/getRule")
    async def get_rule(request: Request, params: dict[str, str]) -> Response:
        return json_response(
            service.get_firewall_policy_rule(params["project"], params["name"], _priority(request))
        )

    @router.post(f"{policy}/removeRule")
    async def remove_rule(request: Request, params: dict[str, str]) -> Response:
        return json_response(
            service.remove_firewall_policy_rule(
                params["project"], params["name"], _priority(request)
            )
        )

    @router.post(f"{policy}/addAssociation")
    async def add_association(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.add_firewall_policy_association(params["project"], params["name"], body)
        )

    @router.post(f"{GLOBAL}/networkFirewallPolicies")
    async def insert_policy(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.insert_firewall_policy(params["project"], body))

    @router.get(f"{GLOBAL}/networkFirewallPolicies")
    async def list_policies(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            _list("compute#firewallPolicyList", service.list_firewall_policies(params["project"]))
        )

    @router.get(policy)
    async def get_policy(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_firewall_policy(params["project"], params["name"]))

    @router.delete(policy)
    async def delete_policy(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.delete_firewall_policy(params["project"], params["name"]))


def _register_global_refusal(router: Router, service: Any, path: str, label: str) -> None:
    """A global load balancer resource does not exist here; say so instead of 404ing."""

    async def refuse(request: Request, params: dict[str, str]) -> Response:
        del request, params
        service.reject_global(label)
        return json_response({})

    router.add("POST", f"{GLOBAL}/{path}", refuse)
    router.add("GET", f"{GLOBAL}/{path}", refuse)
    router.add("GET", f"{GLOBAL}/{path}/{{name}}", refuse)


def _priority(request: Request) -> int:
    """Cloud Armor and NGFW pass the rule priority as a query parameter, not a path segment."""
    raw = request.query_params.get("priority", "0")
    return int(raw) if raw.lstrip("-").isdigit() else 0


def _list(kind: str, items: list) -> dict:
    return {"kind": kind, "id": "projects/minis3ns", "items": items}
