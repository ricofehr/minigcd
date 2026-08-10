"""BigQuery Reservation and Lakehouse (BigLake) — the two data-platform APIs added last."""

from __future__ import annotations

import pytest

from .conftest import PROJECT

LOCATION = "u-france-east1"
BQR = f"/bigqueryreservation/v1/projects/{PROJECT}/locations/{LOCATION}"
BL = f"/biglake/v1/projects/{PROJECT}/locations/{LOCATION}"


class TestCapacityAndReservations:
    @pytest.fixture
    def commitment(self, client) -> str:
        response = client.post(
            f"{BQR}/capacityCommitments?capacityCommitmentId=c1",
            json={"slotCount": 1000, "plan": "ANNUAL"},
        )
        assert response.status_code == 200
        return "c1"

    def test_commitment_is_active(self, client, commitment):
        body = client.get(f"{BQR}/capacityCommitments/{commitment}").json()
        assert body["state"] == "ACTIVE"
        assert body["slotCount"] == "1000"
        assert body["edition"] == "ENTERPRISE_PLUS"

    def test_reservation_within_the_commitment(self, client, commitment):
        del commitment
        response = client.post(f"{BQR}/reservations?reservationId=r1", json={"slotCapacity": 600})
        assert response.status_code == 200
        assert client.get(f"{BQR}/reservations/r1").json()["slotCapacity"] == "600"

    def test_reservations_cannot_exceed_the_purchased_slots(self, client, commitment):
        del commitment
        client.post(f"{BQR}/reservations?reservationId=r1", json={"slotCapacity": 600})
        response = client.post(f"{BQR}/reservations?reservationId=r2", json={"slotCapacity": 600})
        assert response.status_code == 400
        assert "1000 slots purchased" in response.json()["error"]["message"]

    def test_growing_a_reservation_is_checked_too(self, client, commitment):
        del commitment
        client.post(f"{BQR}/reservations?reservationId=r1", json={"slotCapacity": 600})
        response = client.patch(f"{BQR}/reservations/r1", json={"slotCapacity": 2000})
        assert response.status_code == 400

    def test_without_a_commitment_capacity_is_not_policed(self, client):
        """Nothing was bought, so there is no budget to blow — on-demand, effectively."""
        response = client.post(f"{BQR}/reservations?reservationId=r1", json={"slotCapacity": 5000})
        assert response.status_code == 200

    def test_reservation_id_is_required(self, client):
        assert client.post(f"{BQR}/reservations", json={"slotCapacity": 1}).status_code == 400

    def test_list_and_delete(self, client, commitment):
        del commitment
        client.post(f"{BQR}/reservations?reservationId=r1", json={"slotCapacity": 100})
        assert len(client.get(f"{BQR}/reservations").json()["reservations"]) == 1
        assert len(client.get(f"{BQR}/capacityCommitments").json()["capacityCommitments"]) == 1
        assert client.delete(f"{BQR}/reservations/r1").status_code == 200
        assert client.delete(f"{BQR}/capacityCommitments/c1").status_code == 200

    def test_a_google_cloud_region_is_refused(self, client):
        response = client.post(
            f"/bigqueryreservation/v1/projects/{PROJECT}/locations/us-central1/reservations"
            "?reservationId=r1",
            json={"slotCapacity": 100},
        )
        assert response.json()["error"]["details"][0]["rule"] == "single-region"


class TestAssignments:
    @pytest.fixture
    def reservation(self, client) -> str:
        client.post(f"{BQR}/reservations?reservationId=r1", json={"slotCapacity": 100})
        return f"{BQR}/reservations/r1"

    def test_assign_and_search(self, client, reservation):
        response = client.post(
            f"{reservation}/assignments?assignmentId=a1",
            json={"assignee": f"projects/{PROJECT}", "jobType": "QUERY"},
        )
        assert response.json()["state"] == "ACTIVE"
        found = client.get(f"{BQR}:searchAllAssignments?query=assignee=projects/{PROJECT}").json()
        assert len(found["assignments"]) == 1

    def test_search_with_an_unmatched_assignee_is_empty(self, client, reservation):
        client.post(
            f"{reservation}/assignments?assignmentId=a1", json={"assignee": f"projects/{PROJECT}"}
        )
        found = client.get(f"{BQR}:searchAllAssignments?query=assignee=projects/other").json()
        assert found["assignments"] == []

    def test_a_reservation_with_assignments_cannot_be_deleted(self, client, reservation):
        client.post(
            f"{reservation}/assignments?assignmentId=a1", json={"assignee": f"projects/{PROJECT}"}
        )
        response = client.delete(reservation)
        assert response.status_code == 400
        assert "assignment(s)" in response.json()["error"]["message"]

    def test_move_relocates_the_assignment(self, client, reservation):
        client.post(f"{BQR}/reservations?reservationId=r2", json={"slotCapacity": 100})
        client.post(
            f"{reservation}/assignments?assignmentId=a1", json={"assignee": f"projects/{PROJECT}"}
        )
        moved = client.post(
            f"{reservation}/assignments/a1:move",
            json={"destinationId": f"projects/{PROJECT}/locations/{LOCATION}/reservations/r2"},
        ).json()
        assert "/reservations/r2/assignments/a1" in moved["name"]
        assert client.get(f"{reservation}/assignments").json()["assignments"] == []

    def test_assignee_is_required(self, client, reservation):
        response = client.post(f"{reservation}/assignments?assignmentId=a1", json={})
        assert response.status_code == 400

    def test_an_unknown_job_type_is_rejected(self, client, reservation):
        response = client.post(
            f"{reservation}/assignments?assignmentId=a1",
            json={"assignee": f"projects/{PROJECT}", "jobType": "MINING"},
        )
        assert response.status_code == 400


class TestLakehouse:
    @pytest.fixture
    def catalog_name(self, client) -> str:
        assert client.post(f"{BL}/catalogs?catalogId=lake", json={}).status_code == 200
        return f"{BL}/catalogs/lake"

    def test_catalog_database_and_table(self, client, catalog_name):
        client.post(
            f"{catalog_name}/databases?databaseId=raw",
            json={"hiveOptions": {"locationUri": "gs://bucket/raw"}},
        )
        client.post(f"{catalog_name}/databases/raw/tables?tableId=events", json={})
        assert len(client.get(f"{BL}/catalogs").json()["catalogs"]) == 1
        assert len(client.get(f"{catalog_name}/databases").json()["databases"]) == 1
        table = client.get(f"{catalog_name}/databases/raw/tables/events").json()
        assert table["hiveOptions"]["tableType"] == "EXTERNAL_TABLE"

    def test_rename_moves_the_table(self, client, catalog_name):
        client.post(f"{catalog_name}/databases?databaseId=raw", json={})
        client.post(f"{catalog_name}/databases/raw/tables?tableId=events", json={})
        new_name = (
            f"projects/{PROJECT}/locations/{LOCATION}"
            "/catalogs/lake/databases/raw/tables/events_v2"
        )
        assert (
            client.post(
                f"{catalog_name}/databases/raw/tables/events:rename", json={"newName": new_name}
            ).status_code
            == 200
        )
        assert client.get(f"{catalog_name}/databases/raw/tables/events").status_code == 404
        assert client.get(f"{catalog_name}/databases/raw/tables/events_v2").status_code == 200

    def test_deleting_a_catalog_removes_its_databases(self, client, catalog_name):
        client.post(f"{catalog_name}/databases?databaseId=raw", json={})
        assert client.delete(catalog_name).json()["deleteTime"]
        client.post(f"{BL}/catalogs?catalogId=lake", json={})
        assert client.get(f"{catalog_name}/databases").json()["databases"] == []

    def test_ids_are_required(self, client, catalog_name):
        assert client.post(f"{BL}/catalogs", json={}).status_code == 400
        assert client.post(f"{catalog_name}/databases", json={}).status_code == 400

    def test_a_database_on_an_absent_catalog_is_not_found(self, client):
        response = client.post(f"{BL}/catalogs/ghost/databases?databaseId=raw", json={})
        assert response.status_code == 404

    def test_a_google_cloud_region_is_refused(self, client):
        response = client.post(
            f"/biglake/v1/projects/{PROJECT}/locations/us-central1/catalogs?catalogId=lake",
            json={},
        )
        assert response.json()["error"]["details"][0]["rule"] == "single-region"
