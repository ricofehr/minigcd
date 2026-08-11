"""IAM v1 and Service Account Credentials: service accounts, keys, custom roles, tokens."""

from __future__ import annotations

import base64
import json
from typing import Any

from ...domain.errors import AlreadyExists, InvalidArgument, NotFound
from ...domain.names import validate_resource_id
from .base import IamPolicyMixin, ServiceDeps
from .federation import FederationMixin

SERVICE_ACCOUNTS = "service_accounts"
SERVICE_ACCOUNT_KEYS = "service_account_keys"
ROLES = "custom_roles"

TOKEN_LIFETIME_SECONDS = 3600


class IamService(IamPolicyMixin, FederationMixin):
    def __init__(self, deps: ServiceDeps):
        self.deps = deps

    # --- service accounts ---------------------------------------------------------------
    def create_service_account(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        account_id = payload.get("accountId")
        if not account_id:
            raise InvalidArgument("Field 'accountId' is required.")
        validate_resource_id("service account", account_id)

        email = self.deps.universe.service_account_email(account_id, project_id)
        if self.deps.store.get(SERVICE_ACCOUNTS, email) is not None:
            raise AlreadyExists(f"Service account {email!r} already exists.")

        requested = payload.get("serviceAccount", {})
        account = {
            "name": f"projects/{project_id}/serviceAccounts/{email}",
            "projectId": project_id,
            "uniqueId": self.deps.ids.next_id()[:21],
            "email": email,
            "displayName": requested.get("displayName", account_id),
            "description": requested.get("description", ""),
            "oauth2ClientId": self.deps.ids.next_id()[:21],
            "disabled": False,
            "etag": self.deps.ids.next_id()[:8],
        }
        self.deps.store.put(SERVICE_ACCOUNTS, email, account)
        return account

    def get_service_account(self, email: str) -> dict[str, Any]:
        account = self.deps.store.get(SERVICE_ACCOUNTS, self._resolve_email(email))
        if account is None:
            raise NotFound(f"Service account {email!r} not found.")
        return account

    def list_service_accounts(self, project_id: str) -> list[dict[str, Any]]:
        return [
            account
            for _, account in self.deps.store.scan(SERVICE_ACCOUNTS)
            if account.get("projectId") == project_id
        ]

    def update_service_account(self, email: str, payload: dict[str, Any]) -> dict[str, Any]:
        account = self.get_service_account(email)
        for field in ("displayName", "description"):
            if field in payload:
                account[field] = payload[field]
        self.deps.store.put(SERVICE_ACCOUNTS, account["email"], account)
        return account

    def delete_service_account(self, email: str) -> None:
        account = self.get_service_account(email)
        self.deps.store.delete(SERVICE_ACCOUNTS, account["email"])

    def set_service_account_disabled(self, email: str, disabled: bool) -> dict[str, Any]:
        account = self.get_service_account(email)
        account["disabled"] = disabled
        self.deps.store.put(SERVICE_ACCOUNTS, account["email"], account)
        return account

    # --- keys ---------------------------------------------------------------------------
    def create_key(self, email: str) -> dict[str, Any]:
        account = self.get_service_account(email)
        key_id = self.deps.ids.next_id()[:40]
        name = f"projects/{account['projectId']}/serviceAccounts/{account['email']}/keys/{key_id}"
        material = self.build_key_file(account)
        key = {
            "name": name,
            "keyAlgorithm": "KEY_ALG_RSA_2048",
            "keyOrigin": "GOOGLE_PROVIDED",
            "keyType": "USER_MANAGED",
            "validAfterTime": self.deps.clock.now_rfc3339(),
            "privateKeyType": "TYPE_GOOGLE_CREDENTIALS_FILE",
            "privateKeyData": base64.b64encode(json.dumps(material).encode("utf-8")).decode(
                "ascii"
            ),
        }
        self.deps.store.put(SERVICE_ACCOUNT_KEYS, name, key)
        return key

    def build_key_file(self, account: dict[str, Any]) -> dict[str, Any]:
        """A credentials file carrying the S3NS universe domain.

        Google client libraries compare the credential's ``universe_domain`` with the
        client's configured one and abort on mismatch, so the emulator has to state it.
        The key is not a real signing key: nothing here verifies signatures.
        """
        return {
            "type": "service_account",
            "project_id": account["projectId"],
            "private_key_id": self.deps.ids.next_id()[:40],
            "private_key": "-----BEGIN PRIVATE KEY-----\nMINIS3NS-EMULATOR-KEY\n"
            "-----END PRIVATE KEY-----\n",
            "client_email": account["email"],
            "client_id": account["uniqueId"],
            "token_uri": f"https://sts.{self.deps.universe.api_domain}/v1/token",
            "universe_domain": self.deps.universe.api_domain,
        }

    def list_keys(self, email: str) -> list[dict[str, Any]]:
        account = self.get_service_account(email)
        prefix = f"projects/{account['projectId']}/serviceAccounts/{account['email']}/keys/"
        return [
            {key: value for key, value in record.items() if key != "privateKeyData"}
            for _, record in self.deps.store.scan(SERVICE_ACCOUNT_KEYS, prefix)
        ]

    def delete_key(self, name: str) -> None:
        if not self.deps.store.delete(SERVICE_ACCOUNT_KEYS, name):
            raise NotFound(f"Key {name!r} not found.")

    # --- custom roles -------------------------------------------------------------------
    def create_role(self, parent: str, payload: dict[str, Any]) -> dict[str, Any]:
        role_id = payload.get("roleId")
        if not role_id:
            raise InvalidArgument("Field 'roleId' is required.")
        name = f"{parent}/roles/{role_id}"
        if self.deps.store.get(ROLES, name) is not None:
            raise AlreadyExists(f"Role {name!r} already exists.")
        requested = payload.get("role", {})
        role = {
            "name": name,
            "title": requested.get("title", role_id),
            "description": requested.get("description", ""),
            "includedPermissions": requested.get("includedPermissions", []),
            "stage": requested.get("stage", "GA"),
            "etag": self.deps.ids.next_id()[:8],
        }
        self.deps.store.put(ROLES, name, role)
        return role

    def get_role(self, name: str) -> dict[str, Any]:
        role = self.deps.store.get(ROLES, name)
        if role is None:
            raise NotFound(f"Role {name!r} not found.")
        return role

    def list_roles(self, parent: str) -> list[dict[str, Any]]:
        return [role for _, role in self.deps.store.scan(ROLES, f"{parent}/roles/")]

    def delete_role(self, name: str) -> dict[str, Any]:
        role = self.get_role(name)
        role["deleted"] = True
        self.deps.store.put(ROLES, name, role)
        return role

    # --- credentials --------------------------------------------------------------------
    def generate_access_token(self, email: str, scopes: list[str]) -> dict[str, Any]:
        account = self.get_service_account(email)
        return {
            "accessToken": self._mint_token(account["email"], scopes),
            "expireTime": self.deps.clock.rfc3339_in(TOKEN_LIFETIME_SECONDS),
        }

    def _mint_token(self, subject: str, scopes: list[str]) -> str:
        """An opaque, structurally valid token. The gateway never verifies tokens."""
        claims = {
            "sub": subject,
            "scope": " ".join(scopes),
            "universe": self.deps.universe.api_domain,
            "iat": self.deps.clock.now_epoch_millis() // 1000,
        }
        encoded = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
        return f"minis3ns.{encoded}"

    def _resolve_email(self, email_or_id: str) -> str:
        """Accept the email, the unique id, or a bare account id under a known project."""
        if self.deps.store.get(SERVICE_ACCOUNTS, email_or_id) is not None:
            return email_or_id
        for _, account in self.deps.store.scan(SERVICE_ACCOUNTS):
            account_id = account["email"].split("@", 1)[0]
            if email_or_id in (account["uniqueId"], account_id):
                return account["email"]
        return email_or_id
