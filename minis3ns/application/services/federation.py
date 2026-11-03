"""Workforce and Workload Identity Federation — the only way into Cloud de Confiance.

There is no Cloud Identity here, so every human arrives through a **workforce** pool and every
external workload through a **workload identity** pool. The S3NS onboarding flow is explicit
that this is the customer's to build: S3NS hands over an empty organization and a temporary
*bootstrap ID* holding Organization Administrator and nothing else, and the customer grants it
``IAM Workforce Pool Admin``, creates the pool, adds their identity provider and configures the
attribute mapping.
https://documentation.s3ns.fr/docs/get-started-tpc/set-up-identity-provider

That makes it configuration a client writes and can get wrong, which is why it is emulated.
The restriction worth catching is ``google.posix_username``: a workforce provider without that
attribute mapping is perfectly valid on Google Cloud and breaks SSH on Cloud de Confiance.

**Not implemented:** provider keys, pool subjects, and the OIDC web-SSO login flow. Those need
a real identity provider and a browser, which no local emulator can stand in for — the
emulator ends at "your configuration is well formed and resolvable".
"""

from __future__ import annotations

from typing import Any

from ...domain.errors import AlreadyExists, InvalidArgument, NotFound
from ...domain.names import numeric_id, validate_federation_id
from ...domain.operation import done_operation
from ..payload import as_bool, as_dict, as_str
from .base import ServiceDeps

WORKFORCE_POOLS = "iam_workforce_pools"
WORKFORCE_PROVIDERS = "iam_workforce_pool_providers"
WORKLOAD_POOLS = "iam_workload_identity_pools"
WORKLOAD_PROVIDERS = "iam_workload_identity_pool_providers"

GLOBAL = "global"
POSIX_USERNAME_ATTRIBUTE = "google.posix_username"
SUBJECT_ATTRIBUTE = "google.subject"

DEFAULT_SESSION_DURATION = "3600s"

PROVIDER_KINDS = ("oidc", "saml", "aws", "x509")
"""The mutually exclusive blocks describing how to talk to the identity provider."""

WORKFORCE_EXTRA_FIELDS = ("extraAttributesOauth2Client", "detailedAuditLogging")
"""Workforce-only provider blocks. Echoed rather than modelled — dropping a field the caller
set gives Terraform "provider produced inconsistent result after apply"."""

# Id limits, from the real API. Stricter than a general resource name, and the difference is
# exactly the kind that only surfaces at apply time against S3NS.
WORKFORCE_POOL_ID = (6, 63)
WORKLOAD_POOL_ID = (4, 32)
PROVIDER_ID = (4, 32)


class FederationMixin:
    """Pools and providers for both federation flavours.

    Composed into :class:`~minis3ns.application.services.iam.IamService`, which owns the rest
    of ``iam.s3nsapis.fr``, in the same way the load-balancing and hybrid-connectivity mixins
    are composed into ``ComputeService``.
    """

    deps: ServiceDeps

    # --- workforce pools ----------------------------------------------------------------

    def create_workforce_pool(
        self, location: str, pool_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        parent = as_str(payload, "parent")
        if not parent.startswith("organizations/"):
            raise InvalidArgument(
                "Field 'parent' must name an organization, e.g. 'organizations/123'. Workforce "
                "pools are configured at the organization level."
            )
        # From the path only. The real API has no 'location' body field, and honouring one let
        # a caller name a pool the URL never mentioned — invisible to every route that reads it.
        name = self._workforce_name(
            location, _required_id(pool_id, "workforcePoolId", "workforce pool", WORKFORCE_POOL_ID)
        )
        if self.deps.store.get(WORKFORCE_POOLS, name) is not None:
            raise AlreadyExists(f"Workforce pool {name!r} already exists.")

        pool = {
            "name": name,
            "parent": parent,
            "displayName": as_str(payload, "displayName"),
            "description": as_str(payload, "description"),
            "state": "ACTIVE",
            "disabled": as_bool(payload, "disabled"),
            "sessionDuration": as_str(payload, "sessionDuration", DEFAULT_SESSION_DURATION),
        }
        self.deps.store.put(WORKFORCE_POOLS, name, pool)
        return _operation(pool, "WorkforcePool")

    def get_workforce_pool(self, name: str) -> dict[str, Any]:
        pool = self.deps.store.get(WORKFORCE_POOLS, name)
        if pool is None:
            raise NotFound(f"Workforce pool {name!r} not found.")
        return pool

    def list_workforce_pools(self, parent: str, location: str) -> dict[str, Any]:
        prefix = f"locations/{location}/workforcePools/"
        return {
            "workforcePools": [
                pool
                for _, pool in self.deps.store.scan(WORKFORCE_POOLS, prefix)
                if not parent or pool["parent"] == parent
            ]
        }

    def patch_workforce_pool(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        pool = self.get_workforce_pool(name)
        for field in ("displayName", "description", "sessionDuration"):
            if field in payload:
                pool[field] = as_str(payload, field)
        if "disabled" in payload:
            pool["disabled"] = as_bool(payload, "disabled")
        self.deps.store.put(WORKFORCE_POOLS, name, pool)
        return _operation(pool, "WorkforcePool")

    def delete_workforce_pool(self, name: str) -> dict[str, Any]:
        """Soft delete, as the real API does — the id stays taken until it is purged."""
        pool = self.get_workforce_pool(name)
        pool["state"] = "DELETED"
        pool["expireTime"] = self.deps.clock.rfc3339_in(30 * 24 * 3600)
        self.deps.store.put(WORKFORCE_POOLS, name, pool)
        return _operation(pool, "WorkforcePool")

    def undelete_workforce_pool(self, name: str) -> dict[str, Any]:
        pool = self.get_workforce_pool(name)
        pool["state"] = "ACTIVE"
        pool.pop("expireTime", None)
        self.deps.store.put(WORKFORCE_POOLS, name, pool)
        return _operation(pool, "WorkforcePool")

    # --- workforce pool providers -------------------------------------------------------

    def create_workforce_provider(
        self, parent: str, provider_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self.get_workforce_pool(parent)
        provider_id = _required_id(
            provider_id, "workforcePoolProviderId", "workforce pool provider", PROVIDER_ID
        )
        name = f"{parent}/providers/{provider_id}"
        if self.deps.store.get(WORKFORCE_PROVIDERS, name) is not None:
            raise AlreadyExists(f"Workforce pool provider {name!r} already exists.")
        provider = self._build_provider(name, payload, workforce=True)
        self.deps.store.put(WORKFORCE_PROVIDERS, name, provider)
        return _operation(provider, "WorkforcePoolProvider")

    def get_workforce_provider(self, name: str) -> dict[str, Any]:
        provider = self.deps.store.get(WORKFORCE_PROVIDERS, name)
        if provider is None:
            raise NotFound(f"Workforce pool provider {name!r} not found.")
        return provider

    def list_workforce_providers(self, parent: str) -> dict[str, Any]:
        return {
            "workforcePoolProviders": [
                provider
                for _, provider in self.deps.store.scan(WORKFORCE_PROVIDERS, f"{parent}/providers/")
            ]
        }

    def patch_workforce_provider(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        provider = self.get_workforce_provider(name)
        merged = {**provider, **payload}
        updated = self._build_provider(name, merged, workforce=True)
        self.deps.store.put(WORKFORCE_PROVIDERS, name, updated)
        return _operation(updated, "WorkforcePoolProvider")

    def delete_workforce_provider(self, name: str) -> dict[str, Any]:
        provider = self.get_workforce_provider(name)
        provider["state"] = "DELETED"
        provider["expireTime"] = self.deps.clock.rfc3339_in(30 * 24 * 3600)
        self.deps.store.put(WORKFORCE_PROVIDERS, name, provider)
        return _operation(provider, "WorkforcePoolProvider")

    def undelete_workforce_provider(self, name: str) -> dict[str, Any]:
        """Providers soft-delete like pools, so they need the same way back.

        Without it a ``tofu destroy`` followed by ``tofu apply`` fails: the id is still taken.
        """
        provider = self.get_workforce_provider(name)
        provider["state"] = "ACTIVE"
        provider.pop("expireTime", None)
        self.deps.store.put(WORKFORCE_PROVIDERS, name, provider)
        return _operation(provider, "WorkforcePoolProvider")

    # --- workload identity pools --------------------------------------------------------

    def create_workload_pool(
        self, project_id: str, location: str, pool_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        name = self._workload_name(
            project_id,
            location,
            _required_id(
                pool_id, "workloadIdentityPoolId", "workload identity pool", WORKLOAD_POOL_ID
            ),
        )
        if self.deps.store.get(WORKLOAD_POOLS, name) is not None:
            raise AlreadyExists(f"Workload identity pool {name!r} already exists.")
        pool = {
            "name": name,
            "displayName": as_str(payload, "displayName"),
            "description": as_str(payload, "description"),
            "state": "ACTIVE",
            "disabled": as_bool(payload, "disabled"),
        }
        self.deps.store.put(WORKLOAD_POOLS, name, pool)
        return _operation(pool, "WorkloadIdentityPool")

    def get_workload_pool(self, name: str) -> dict[str, Any]:
        pool = self.deps.store.get(WORKLOAD_POOLS, name)
        if pool is None:
            raise NotFound(f"Workload identity pool {name!r} not found.")
        return pool

    def list_workload_pools(self, parent: str) -> dict[str, Any]:
        return {
            "workloadIdentityPools": [
                pool
                for _, pool in self.deps.store.scan(
                    WORKLOAD_POOLS, f"{parent}/workloadIdentityPools/"
                )
            ]
        }

    def patch_workload_pool(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        pool = self.get_workload_pool(name)
        for field in ("displayName", "description"):
            if field in payload:
                pool[field] = as_str(payload, field)
        if "disabled" in payload:
            pool["disabled"] = as_bool(payload, "disabled")
        self.deps.store.put(WORKLOAD_POOLS, name, pool)
        return _operation(pool, "WorkloadIdentityPool")

    def delete_workload_pool(self, name: str) -> dict[str, Any]:
        pool = self.get_workload_pool(name)
        pool["state"] = "DELETED"
        pool["expireTime"] = self.deps.clock.rfc3339_in(30 * 24 * 3600)
        self.deps.store.put(WORKLOAD_POOLS, name, pool)
        return _operation(pool, "WorkloadIdentityPool")

    def undelete_workload_pool(self, name: str) -> dict[str, Any]:
        pool = self.get_workload_pool(name)
        pool["state"] = "ACTIVE"
        pool.pop("expireTime", None)
        self.deps.store.put(WORKLOAD_POOLS, name, pool)
        return _operation(pool, "WorkloadIdentityPool")

    def list_attestation_rules(self, name: str) -> dict[str, Any]:
        """Trust-boundary rules on a workload identity pool. Always empty here.

        The route has to exist even so: the Terraform provider calls it during its read, and a
        404 made it conclude the pool had vanished — "root object was present, but now absent",
        which fails the apply rather than reporting anything useful.
        """
        self.get_workload_pool(name)
        return {"attestationRules": []}

    # --- workload identity pool providers -----------------------------------------------

    def create_workload_provider(
        self, parent: str, provider_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self.get_workload_pool(parent)
        provider_id = _required_id(
            provider_id,
            "workloadIdentityPoolProviderId",
            "workload identity pool provider",
            PROVIDER_ID,
        )
        name = f"{parent}/providers/{provider_id}"
        if self.deps.store.get(WORKLOAD_PROVIDERS, name) is not None:
            raise AlreadyExists(f"Workload identity pool provider {name!r} already exists.")
        provider = self._build_provider(name, payload, workforce=False)
        self.deps.store.put(WORKLOAD_PROVIDERS, name, provider)
        return _operation(provider, "WorkloadIdentityPoolProvider")

    def get_workload_provider(self, name: str) -> dict[str, Any]:
        provider = self.deps.store.get(WORKLOAD_PROVIDERS, name)
        if provider is None:
            raise NotFound(f"Workload identity pool provider {name!r} not found.")
        return provider

    def list_workload_providers(self, parent: str) -> dict[str, Any]:
        return {
            "workloadIdentityPoolProviders": [
                provider
                for _, provider in self.deps.store.scan(WORKLOAD_PROVIDERS, f"{parent}/providers/")
            ]
        }

    def patch_workload_provider(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        provider = self.get_workload_provider(name)
        updated = self._build_provider(name, {**provider, **payload}, workforce=False)
        self.deps.store.put(WORKLOAD_PROVIDERS, name, updated)
        return _operation(updated, "WorkloadIdentityPoolProvider")

    def delete_workload_provider(self, name: str) -> dict[str, Any]:
        provider = self.get_workload_provider(name)
        provider["state"] = "DELETED"
        provider["expireTime"] = self.deps.clock.rfc3339_in(30 * 24 * 3600)
        self.deps.store.put(WORKLOAD_PROVIDERS, name, provider)
        return _operation(provider, "WorkloadIdentityPoolProvider")

    def undelete_workload_provider(self, name: str) -> dict[str, Any]:
        provider = self.get_workload_provider(name)
        provider["state"] = "ACTIVE"
        provider.pop("expireTime", None)
        self.deps.store.put(WORKLOAD_PROVIDERS, name, provider)
        return _operation(provider, "WorkloadIdentityPoolProvider")

    # --- audience resolution, for STS ---------------------------------------------------

    def resolve_audience(self, audience: str) -> dict[str, Any] | None:
        """Resolve an STS audience to the provider it names, or ``None`` if it names none.

        The two documented forms are::

            //iam.s3nsapis.fr/locations/global/workforcePools/POOL/providers/PROVIDER
            //iam.s3nsapis.fr/projects/N/locations/global/workloadIdentityPools/POOL/providers/P

        The bare resource name is accepted too, because that is what
        ``gcloud iam workforce-pools create-login-config`` takes as its ``--audience``.

        Anything that is not one of those is not a pool reference, and the caller leaves it
        alone — the emulator only gets strict once you have told it which pool you mean.
        """
        resource = _strip_host(audience)
        if "/workforcePools/" in resource:
            pool = self._require_usable(self.get_workforce_pool(_pool_of(resource)), audience)
            return self._resolved_provider(resource, self.get_workforce_provider, pool, audience)
        if "/workloadIdentityPools/" in resource:
            # A real credential config names the project by *number*, and pools are stored
            # under whatever the creating URL carried — usually the id. Try both rather than
            # refuse the one audience shape every workload actually sends.
            for candidate in self._workload_candidates(resource):
                stored = self.deps.store.get(WORKLOAD_POOLS, _pool_of(candidate))
                if stored is not None:
                    pool = self._require_usable(stored, audience)
                    return self._resolved_provider(
                        candidate, self.get_workload_provider, pool, audience
                    )
            raise InvalidArgument(
                f"Audience {audience!r} names a workload identity pool that does not exist."
            )
        return None

    def _workload_candidates(self, resource: str) -> list[str]:
        """The audience as sent, plus the same name with the project number resolved to its id."""
        parts = resource.split("/")
        if len(parts) < 2 or parts[0] != "projects":
            return [resource]
        candidates = [resource]
        for _, project in self.deps.store.scan("projects"):
            if project.get("projectNumber") == parts[1]:
                candidates.append("/".join(["projects", project["projectId"], *parts[2:]]))
        return candidates

    def _resolved_provider(
        self, resource: str, getter: Any, pool: dict[str, Any], audience: str
    ) -> dict[str, Any]:
        """The provider the audience names, or the pool when it names no provider."""
        if "/providers/" not in resource:
            return pool
        return self._require_usable(getter(resource), audience)

    def _require_usable(self, resource: dict[str, Any], audience: str) -> dict[str, Any]:
        """A soft-deleted or disabled pool cannot back an exchange, even though it still exists.

        "My login config points at the pool I deleted" is one of the failures worth catching,
        and a presence check alone would miss it.
        """
        if resource.get("state") == "DELETED":
            raise InvalidArgument(
                f"Audience {audience!r} names {resource['name']!r}, which is deleted."
            )
        if resource.get("disabled"):
            raise InvalidArgument(
                f"Audience {audience!r} names {resource['name']!r}, which is disabled."
            )
        return resource

    # --- helpers ------------------------------------------------------------------------

    def _build_provider(
        self, name: str, payload: dict[str, Any], workforce: bool
    ) -> dict[str, Any]:
        mapping = as_dict(payload, "attributeMapping")
        if SUBJECT_ATTRIBUTE not in mapping:
            # Required by Google Cloud itself, so this is an ordinary bad request rather than
            # an S3NS parity violation.
            raise InvalidArgument(
                f"Field 'attributeMapping' must map {SUBJECT_ATTRIBUTE!r}, which identifies the "
                "principal."
            )
        if workforce:
            self.deps.parity.check_workforce_attribute_mapping(mapping)

        provider: dict[str, Any] = {
            "name": name,
            "displayName": as_str(payload, "displayName"),
            "description": as_str(payload, "description"),
            "state": as_str(payload, "state", "ACTIVE"),
            "disabled": as_bool(payload, "disabled"),
            "attributeMapping": mapping,
            "attributeCondition": as_str(payload, "attributeCondition"),
        }
        kinds = [kind for kind in PROVIDER_KINDS if payload.get(kind)]
        if len(kinds) > 1:
            raise InvalidArgument(
                f"A provider describes one identity source; got {', '.join(kinds)}."
            )
        for kind in kinds:
            block = as_dict(payload, kind)
            provider[kind] = self._redact_client_secret(block) if kind == "oidc" else block
        if workforce:
            for field in WORKFORCE_EXTRA_FIELDS:
                if payload.get(field):
                    provider[field] = as_dict(payload, field)
        return provider

    def _redact_client_secret(self, oidc: dict[str, Any]) -> dict[str, Any]:
        """Replace an OIDC client secret with its thumbprint, as the real API does.

        ``clientSecret.value.plainText`` is INPUT_ONLY upstream; the response carries only a
        thumbprint. Echoing the secret would put it in every list response and, with
        ``MINIS3NS_PERSIST``, in the snapshot on disk — the same reason an SSL ``privateKey``
        and a VPN ``sharedSecret`` are dropped elsewhere.

        It also matters for Terraform: the provider reads the thumbprint unconditionally, so a
        response carrying ``plainText`` and no ``thumbprint`` panics it mid-apply.
        """
        secret = as_dict(oidc, "clientSecret")
        if not secret:
            return oidc
        plain = as_str(as_dict(secret, "value"), "plainText")
        redacted = dict(oidc)
        redacted["clientSecret"] = {"value": {"thumbprint": numeric_id(plain)[:16]}}
        return redacted

    def _workforce_name(self, location: str, pool_id: str) -> str:
        return f"locations/{_segment(location, 'location')}/workforcePools/{pool_id}"

    def _workload_name(self, project_id: str, location: str, pool_id: str) -> str:
        return f"projects/{project_id}/locations/{location}/workloadIdentityPools/{pool_id}"


def _strip_host(audience: str) -> str:
    """``//iam.s3nsapis.fr/locations/...`` or ``https://iam.../locations/...`` -> the resource.

    A bare resource name is returned untouched: splitting on ``//`` unconditionally would eat
    its first segment and look up a pool that never existed.
    """
    _, separator, remainder = audience.partition("//")
    if not separator:
        return audience
    _, _, resource = remainder.partition("/")
    return resource


def _pool_of(resource: str) -> str:
    return resource.split("/providers/")[0]


def _segment(value: str, field: str) -> str:
    """A single path segment. A value containing '/' would forge a name no route can reach."""
    if "/" in value:
        raise InvalidArgument(f"Field {field!r} must be a single path segment, got {value!r}.")
    return value


def _required_id(value: str, field: str, kind: str, limits: tuple[int, int]) -> str:
    if not value:
        raise InvalidArgument(f"Query parameter {field!r} is required.")
    return validate_federation_id(kind, value, *limits)


def _operation(resource: dict[str, Any], message: str) -> dict[str, Any]:
    """Federation mutations return a long-running operation; the emulator's is already done.

    ``@type`` and the operation name both matter: a client decodes ``response`` by the first,
    and polls the second when it does not trust ``done``.
    """
    return done_operation(
        f"{resource['name']}/operations/done",
        resource,
        f"type.googleapis.com/google.iam.v1.{message}",
    )
