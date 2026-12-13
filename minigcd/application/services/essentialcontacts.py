"""Essential Contacts v1: who Cloud de Confiance notifies about a project, folder or org.

Cloud de Confiance documents seven notification categories. ``TECHNICAL_INCIDENTS``, which
Google Cloud still accepts, is not one of them and is refused with ``contacts-category``.
No notification is ever sent.
"""

from __future__ import annotations

import re
from typing import Any

from ...domain.errors import InvalidArgument
from ..payload import apply_update_mask, as_str
from .base import Collection, ServiceDeps

_FIELDS = ("email", "notificationCategorySubscriptions", "languageTag")
_OUTPUT_ONLY = ("name", "validationState", "validateTime")
_PARENT = re.compile(r"^(projects|folders|organizations)/[^/]+$")


class EssentialContactsService:
    """Use cases for essentialcontacts.s3nsapis.fr."""

    def __init__(self, deps: ServiceDeps):
        self.deps = deps
        self.contacts = Collection(deps.store, "essentialcontacts_contacts", "Contact")

    def create_contact(self, parent: str, payload: dict[str, Any]) -> dict[str, Any]:
        if not _PARENT.match(parent):
            raise InvalidArgument(f"Parent {parent!r} must be a project, folder or organization.")
        if not as_str(payload, "email"):
            raise InvalidArgument("Field 'email' is required.")
        self.deps.parity.check_contact_categories(payload)
        name = f"{parent}/contacts/{self.deps.ids.next_id()[:12]}"
        contact = {field: payload[field] for field in _FIELDS if field in payload}
        contact.update(
            name=name, validationState="VALID", validateTime=self.deps.clock.now_rfc3339()
        )
        return self.contacts.create(name, contact)

    def get_contact(self, name: str) -> dict[str, Any]:
        return self.contacts.get(name)

    def list_contacts(self, parent: str) -> dict[str, Any]:
        return {"contacts": self.contacts.list(f"{parent}/contacts/")}

    def patch_contact(self, name: str, payload: dict[str, Any], update_mask: str) -> dict[str, Any]:
        contact = self.get_contact(name)
        body = {field: payload[field] for field in _FIELDS if field in payload}
        patched = apply_update_mask(contact, body, update_mask, _OUTPUT_ONLY)
        self.deps.parity.check_contact_categories(patched)
        return self.contacts.put(name, patched)

    def delete_contact(self, name: str) -> dict[str, Any]:
        self.contacts.delete(name)
        return {}
