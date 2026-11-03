"""Storage Transfer Service: transfer jobs and agent pools, with no data moved."""

from __future__ import annotations

import json

import pytest

from .conftest import PROJECT

ST = "/storagetransfer/v1"
SCHEDULE = {
    "scheduleStartDate": {"year": 2026, "month": 12, "day": 1},
    "startTimeOfDay": {"hours": 2},
}


def _job(**spec) -> dict:
    return {
        "projectId": PROJECT,
        "description": "nightly copy",
        "transferSpec": spec
        or {
            "gcsDataSource": {"bucketName": "source", "path": "export/"},
            "gcsDataSink": {"bucketName": "sink", "path": "import/"},
        },
        "schedule": SCHEDULE,
    }


def _rule(response) -> str:
    return response.json()["error"]["details"][0]["rule"]


def _list(client) -> list:
    query = json.dumps({"projectId": PROJECT})
    return client.get(f"{ST}/transferJobs", params={"filter": query}).json()["transferJobs"]


class TestTransferJobs:
    def test_scheduled_bucket_to_bucket_job(self, client):
        created = client.post(f"{ST}/transferJobs", json=_job()).json()
        assert created["name"].startswith("transferJobs/")
        read = client.get(f"/storagetransfer/v1/{created['name']}?projectId={PROJECT}").json()
        assert read["transferSpec"] == _job()["transferSpec"]
        assert read["schedule"] == SCHEDULE
        assert read["status"] == "ENABLED"
        assert [job["name"] for job in _list(client)] == [created["name"]]

    def test_a_client_supplied_name_is_kept(self, client):
        created = client.post(f"{ST}/transferJobs", json={**_job(), "name": "transferJobs/x"})
        assert created.json()["name"] == "transferJobs/x"

    def test_a_posix_job_through_an_agent_pool(self, client):
        spec = {
            "posixDataSource": {"rootDirectory": "/srv/archive"},
            "sourceAgentPoolName": f"projects/{PROJECT}/agentPools/onprem",
            "gcsDataSink": {"bucketName": "sink"},
        }
        assert client.post(f"{ST}/transferJobs", json=_job(**spec)).status_code == 200

    def test_deleting_through_the_status_hides_the_job(self, client):
        name = client.post(f"{ST}/transferJobs", json=_job()).json()["name"]
        patched = client.patch(
            f"{ST}/{name}",
            json={
                "projectId": PROJECT,
                "transferJob": {"status": "DELETED"},
                "updateTransferJobFieldMask": "status",
            },
        ).json()
        assert patched["status"] == "DELETED" and "deletionTime" in patched
        assert _list(client) == []

    def test_delete_method(self, client):
        name = client.post(f"{ST}/transferJobs", json=_job()).json()["name"]
        assert client.delete(f"{ST}/{name}?projectId={PROJECT}").status_code == 200
        assert _list(client) == []

    def test_patch_with_a_field_mask(self, client):
        name = client.post(f"{ST}/transferJobs", json=_job()).json()["name"]
        patched = client.patch(
            f"{ST}/{name}",
            json={
                "projectId": PROJECT,
                "transferJob": {"description": "weekly"},
                "updateTransferJobFieldMask": "description",
            },
        ).json()
        assert patched["description"] == "weekly"
        assert patched["schedule"] == SCHEDULE

    @pytest.mark.parametrize(
        "source", ["azureBlobStorageDataSource", "httpDataSource", "awsS3DataSource"]
    )
    def test_refused_sources(self, client, source):
        response = client.post(f"{ST}/transferJobs", json=_job(**{source: {}}))
        assert _rule(response) == "transfer-source"

    def test_event_driven_transfers_are_refused(self, client):
        body = {**_job(), "eventStream": {"name": f"projects/{PROJECT}/subscriptions/s"}}
        assert _rule(client.post(f"{ST}/transferJobs", json=body)) == "transfer-event-driven"

    def test_a_patch_cannot_add_an_event_stream(self, client):
        name = client.post(f"{ST}/transferJobs", json=_job()).json()["name"]
        response = client.patch(
            f"{ST}/{name}",
            json={
                "projectId": PROJECT,
                "transferJob": {"eventStream": {"name": "s"}},
                "updateTransferJobFieldMask": "eventStream",
            },
        )
        assert _rule(response) == "transfer-event-driven"

    def test_an_unprefixed_project_is_refused(self, client):
        body = {**_job(), "projectId": "demo-project"}
        assert _rule(client.post(f"{ST}/transferJobs", json=body)) == "project-prefix"

    def test_a_job_of_another_project_is_not_found(self, client):
        name = client.post(f"{ST}/transferJobs", json=_job()).json()["name"]
        assert client.get(f"{ST}/{name}?projectId=s3ns:other").status_code == 404

    def test_an_invalid_project_stores_nothing(self, client):
        body = {**_job(), "projectId": "s3ns:Bad_ID!", "name": "transferJobs/orphan"}
        assert client.post(f"{ST}/transferJobs", json=body).status_code == 400
        assert client.post(f"{ST}/transferJobs", json=_job()).status_code == 200
        assert client.get(f"{ST}/transferJobs/orphan?projectId={PROJECT}").status_code == 404

    def test_a_mask_cannot_clear_the_project_or_the_status(self, client):
        name = client.post(f"{ST}/transferJobs", json=_job()).json()["name"]
        client.patch(
            f"{ST}/{name}",
            json={
                "projectId": PROJECT,
                "transferJob": {},
                "updateTransferJobFieldMask": "projectId,status",
            },
        )
        assert [job["name"] for job in _list(client)] == [name]

    def test_get_and_delete_need_a_project(self, client):
        name = client.post(f"{ST}/transferJobs", json=_job()).json()["name"]
        assert client.get(f"{ST}/{name}").status_code == 400
        assert client.delete(f"{ST}/{name}").status_code == 400

    def test_list_needs_a_project_filter(self, client):
        assert client.get(f"{ST}/transferJobs").status_code == 400


class TestAgentPools:
    POOLS = f"{ST}/projects/{PROJECT}/agentPools"

    def test_agent_pool_round_trip(self, client):
        body = {"displayName": "On-premises", "bandwidthLimit": {"limitMbps": "500"}}
        created = client.post(f"{self.POOLS}?agentPoolId=onprem", json=body).json()
        assert created["name"] == f"projects/{PROJECT}/agentPools/onprem"
        read = client.get(f"{self.POOLS}/onprem").json()
        assert read["state"] == "CREATED"
        assert read["bandwidthLimit"] == {"limitMbps": "500"}
        assert len(client.get(self.POOLS).json()["agentPools"]) == 1

    def test_patch_and_delete(self, client):
        client.post(f"{self.POOLS}?agentPoolId=onprem", json={"displayName": "a"})
        patched = client.patch(
            f"{self.POOLS}/onprem?updateMask=displayName", json={"displayName": "b"}
        ).json()
        assert patched["displayName"] == "b"
        assert client.delete(f"{self.POOLS}/onprem").status_code == 200
        assert client.get(f"{self.POOLS}/onprem").status_code == 404
