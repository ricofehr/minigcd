"""Essential Contacts: contacts on projects, folders and organizations."""

from __future__ import annotations

import pytest

from .conftest import PROJECT

EC = f"/essentialcontacts/v1/projects/{PROJECT}"
SECURITY = {
    "email": "secops@example.fr",
    "notificationCategorySubscriptions": ["SECURITY", "TECHNICAL"],
    "languageTag": "fr",
}


def _rule(response) -> str:
    return response.json()["error"]["details"][0]["rule"]


class TestContacts:
    def test_project_contact_round_trip(self, client):
        created = client.post(f"{EC}/contacts", json=SECURITY).json()
        assert created["name"].startswith(f"projects/{PROJECT}/contacts/")
        read = client.get(f"/essentialcontacts/v1/{created['name']}").json()
        for field, value in SECURITY.items():
            assert read[field] == value
        assert read["validationState"] == "VALID"
        assert [c["name"] for c in client.get(f"{EC}/contacts").json()["contacts"]] == [
            created["name"]
        ]

    @pytest.mark.parametrize("parent", ["folders/123", "organizations/456"])
    def test_folder_and_organization_contacts(self, client, parent):
        response = client.post(f"/essentialcontacts/v1/{parent}/contacts", json=SECURITY)
        assert response.status_code == 200
        assert response.json()["name"].startswith(f"{parent}/contacts/")

    def test_technical_incidents_is_refused(self, client):
        body = {**SECURITY, "notificationCategorySubscriptions": ["TECHNICAL_INCIDENTS"]}
        assert _rule(client.post(f"{EC}/contacts", json=body)) == "contacts-category"

    def test_a_patch_cannot_add_technical_incidents(self, client):
        name = client.post(f"{EC}/contacts", json=SECURITY).json()["name"]
        response = client.patch(
            f"/essentialcontacts/v1/{name}?updateMask=notificationCategorySubscriptions",
            json={"notificationCategorySubscriptions": ["TECHNICAL_INCIDENTS"]},
        )
        assert _rule(response) == "contacts-category"

    def test_patch_and_delete(self, client):
        name = client.post(f"{EC}/contacts", json=SECURITY).json()["name"]
        patched = client.patch(
            f"/essentialcontacts/v1/{name}?updateMask=languageTag", json={"languageTag": "en"}
        ).json()
        assert patched["languageTag"] == "en" and patched["email"] == SECURITY["email"]
        assert client.delete(f"/essentialcontacts/v1/{name}").status_code == 200
        assert client.get(f"/essentialcontacts/v1/{name}").status_code == 404

    def test_an_unprefixed_project_is_refused(self, client):
        response = client.post(
            "/essentialcontacts/v1/projects/demo-project/contacts", json=SECURITY
        )
        assert _rule(response) == "project-prefix"

    def test_a_nested_parent_is_refused(self, client):
        response = client.post("/essentialcontacts/v1/projects/a/b/contacts", json=SECURITY)
        assert response.status_code == 400

    def test_an_email_is_required(self, client):
        assert client.post(f"{EC}/contacts", json={}).status_code == 400
