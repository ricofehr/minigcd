"""API Discovery Service.

Serves the directory of emulated APIs and a discovery document per API. Both are generated
rather than stored: the directory comes from :mod:`minis3ns.domain.catalog`, and the method
list of a document comes from the live route table, so a discovery document cannot drift from
what the emulator actually serves.

The documents are thinner than Google's — parameters and schemas are not described, because
the emulator has no schema registry to describe them from. They carry what a client uses to
*reach* an API (``rootUrl``, ``basePath``, ``servicePath``) and an honest list of the methods
that exist, which is what discovery is consulted for locally.
"""

from __future__ import annotations

from typing import Any

from ...domain import catalog
from ...domain.errors import NotFound
from .base import ServiceDeps

DISCOVERY_VERSION = "v1"
PARAMETER_PATTERN = "{"


class DiscoveryService:
    """Use cases for the discovery endpoint (``www.s3nsapis.fr/discovery/v1``)."""

    def __init__(self, deps: ServiceDeps):
        self.deps = deps
        self._templates: dict[str, list[tuple[str, str]]] = {}

    def bind_routes(self, templates: dict[str, list[tuple[str, str]]]) -> None:
        """Called by the gateway once the route tables exist.

        Late binding rather than constructor injection because the routers are built *from*
        the context this service already lives in; passing them in would be a cycle.
        """
        self._templates = templates

    def list_apis(self, name: str = "", preferred: bool = False) -> dict[str, Any]:
        del preferred
        items = [
            self._directory_entry(service)
            for service in catalog.emulated()
            if not name or service.key == name
        ]
        return {
            "kind": "discovery#directoryList",
            "discoveryVersion": DISCOVERY_VERSION,
            "items": items,
        }

    def get_rest(self, api: str, version: str) -> dict[str, Any]:
        service = catalog.get(api)
        if service is None or not service.is_emulated:
            raise NotFound(
                f"No discovery document for {api!r} version {version!r}. Run "
                "'minis3ns catalog' to list the emulated APIs."
            )
        if version not in service.versions:
            raise NotFound(
                f"{service.title} is emulated at version(s) {', '.join(service.versions)}, "
                f"not {version!r}."
            )
        root_url = self.deps.link_for(service.host_prefix, "/")
        # The path root a client should actually use depends on how it is attached: the
        # native root only works when the Host header identifies the service, so in
        # endpoint-override mode the document has to advertise the synthetic root instead.
        path_root = service.native_root if self.deps.link_base is None else service.synthetic_root
        return {
            "kind": "discovery#restDescription",
            "discoveryVersion": DISCOVERY_VERSION,
            "id": f"{api}:{version}",
            "name": api,
            "version": version,
            "title": service.title,
            "description": f"{service.title} on Cloud de Confiance, emulated by minis3ns.",
            "documentationLink": "https://documentation.s3ns.fr/products",
            "protocol": "rest",
            "rootUrl": root_url,
            "servicePath": f"{path_root.lstrip('/')}/{version}/".lstrip("/"),
            "basePath": f"{path_root}/{version}/",
            "baseUrl": f"{root_url.rstrip('/')}{path_root}/{version}/",
            "mtlsRootUrl": root_url,
            "universeDomain": self.deps.universe.api_domain,
            "ownerDomain": self.deps.universe.api_domain,
            "ownerName": "S3NS",
            "parameters": _COMMON_PARAMETERS,
            "methods": self._methods(service.key, version),
        }

    # --- helpers ------------------------------------------------------------------------

    def _directory_entry(self, service: catalog.ServiceDescriptor) -> dict[str, Any]:
        version = service.default_version
        return {
            "kind": "discovery#directoryItem",
            "id": f"{service.key}:{version}",
            "name": service.key,
            "version": version,
            "title": service.title,
            "description": f"{service.title} on Cloud de Confiance.",
            "discoveryRestUrl": self.deps.link_for(
                "discovery", f"/discovery/{DISCOVERY_VERSION}/apis/{service.key}/{version}/rest"
            ),
            "documentationLink": "https://documentation.s3ns.fr/products",
            "preferred": True,
        }

    def _methods(self, key: str, version: str) -> dict[str, Any]:
        """One entry per registered route, keyed by a stable synthetic method id."""
        methods: dict[str, Any] = {}
        for http_method, template in self._templates.get(key, []):
            if not template.startswith((f"/{version}/", f"/{version}:")) and (
                f"/{version}/" not in template
            ):
                continue
            method_id = _method_id(key, http_method, template)
            methods[method_id] = {
                "id": f"{key}.{method_id}",
                "path": template.lstrip("/"),
                "httpMethod": http_method,
                "parameterOrder": _parameters_of(template),
            }
        return methods


def _method_id(key: str, http_method: str, template: str) -> str:
    """``POST /v1/projects/{project}/topics/{topic}:publish`` -> ``topics.publish``."""
    path, _, custom = template.partition(":")
    segments = [part for part in path.split("/") if part and PARAMETER_PATTERN not in part]
    collection = segments[-1] if len(segments) > 1 else key
    verb = custom or _VERBS.get(http_method, http_method.lower())
    return f"{collection}.{verb}"


def _parameters_of(template: str) -> list[str]:
    return [
        part.strip("{}").removesuffix("=**")
        for part in template.replace(":", "/").split("/")
        if part.startswith(PARAMETER_PATTERN)
    ]


_VERBS = {
    "GET": "get",
    "POST": "create",
    "PUT": "update",
    "PATCH": "patch",
    "DELETE": "delete",
}

_COMMON_PARAMETERS = {
    "alt": {
        "type": "string",
        "description": "Data format for the response.",
        "default": "json",
        "enum": ["json"],
        "location": "query",
    },
    "prettyPrint": {
        "type": "boolean",
        "description": "Returns response with indentations and line breaks.",
        "default": "true",
        "location": "query",
    },
    "quotaUser": {
        "type": "string",
        "description": "An opaque string that represents a user for quota purposes.",
        "location": "query",
    },
}
