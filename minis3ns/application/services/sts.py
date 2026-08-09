"""Security Token Service v1 — the entry point for workforce and workload identity federation.

S3NS has no Cloud Identity, so federation is the documented way in. The emulator accepts any
subject token and returns an opaque access token: it is a development tool, not an
authorization boundary, and the README says so.
"""

from __future__ import annotations

import base64
import json
from typing import Any

from ...domain.errors import InvalidArgument
from .base import ServiceDeps

TOKEN_EXCHANGE_GRANT = "urn:ietf:params:oauth:grant-type:token-exchange"
JWT_BEARER_GRANT = "urn:ietf:params:oauth:grant-type:jwt-bearer"
"""What ``service_account.Credentials.refresh()`` sends — i.e. what a ``minis3ns seed`` key
file triggers, since its ``token_uri`` points here."""

SUPPORTED_GRANTS = frozenset({TOKEN_EXCHANGE_GRANT, JWT_BEARER_GRANT})
ACCESS_TOKEN_TYPE = "urn:ietf:params:oauth:token-type:access_token"
TOKEN_LIFETIME_SECONDS = 3600


class StsService:
    def __init__(self, deps: ServiceDeps):
        self.deps = deps

    def exchange_token(self, payload: dict[str, Any]) -> dict[str, Any]:
        grant_type = payload.get("grantType") or payload.get("grant_type")
        if grant_type not in SUPPORTED_GRANTS:
            raise InvalidArgument(
                f"Unsupported grant type {grant_type!r}; expected one of "
                f"{', '.join(sorted(SUPPORTED_GRANTS))}."
            )
        if grant_type == JWT_BEARER_GRANT:
            return self.issue_oauth2_token()
        audience = payload.get("audience") or payload.get("subjectTokenType", "")
        claims = {
            "aud": audience,
            "universe": self.deps.universe.api_domain,
            "iat": self.deps.clock.now_epoch_millis() // 1000,
            "exp": self.deps.clock.now_epoch_millis() // 1000 + TOKEN_LIFETIME_SECONDS,
        }
        encoded = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
        return {
            "access_token": f"minis3ns.sts.{encoded}",
            "issued_token_type": ACCESS_TOKEN_TYPE,
            "token_type": "Bearer",
            "expires_in": TOKEN_LIFETIME_SECONDS,
        }

    def introspect(self, payload: dict[str, Any]) -> dict[str, Any]:
        token = payload.get("token", "")
        return {
            "active": token.startswith("minis3ns."),
            "iss": f"https://sts.{self.deps.universe.api_domain}",
            "exp": self.deps.clock.now_epoch_millis() // 1000 + TOKEN_LIFETIME_SECONDS,
        }

    def issue_oauth2_token(self) -> dict[str, Any]:
        """The ``oauth2`` token endpoint used by service-account-key credential flows."""
        return {
            "access_token": f"minis3ns.oauth2.{self.deps.ids.next_id()[:24]}",
            "token_type": "Bearer",
            "expires_in": TOKEN_LIFETIME_SECONDS,
        }
