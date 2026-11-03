"""Cloud Run v2: services, jobs and executions, with the Cloud de Confiance restrictions."""

from __future__ import annotations

import pytest

from .conftest import PROJECT

PARENT = f"projects/{PROJECT}/locations/u-france-east1"
RUN = f"/run/v2/{PARENT}"
IMAGE = "u-france-east1-docker.pkg.dev/s3ns:demo-project/apps/web:1"
DIRECT_VPC = {"networkInterfaces": [{"network": "vpc", "subnetwork": "subnet"}]}


def _service(**template) -> dict:
    return {
        "labels": {"example": "basic"},
        "template": {"containers": [{"image": IMAGE}], "vpcAccess": DIRECT_VPC, **template},
    }


def _job(**task_template) -> dict:
    return {
        "template": {
            "taskCount": 2,
            "template": {"containers": [{"image": IMAGE}], **task_template},
        }
    }


def _rule(response) -> str:
    return response.json()["error"]["details"][0]["rule"]


class TestServices:
    def test_service_round_trip(self, client):
        operation = client.post(f"{RUN}/services?serviceId=web", json=_service()).json()
        assert operation["done"] is True
        assert operation["response"]["@type"].endswith("run.v2.Service")
        read = client.get(f"{RUN}/services/web").json()
        assert read["template"]["containers"] == [{"image": IMAGE}]
        assert read["template"]["vpcAccess"] == DIRECT_VPC
        assert read["uri"].endswith(".u-france-east1.s3nsrun.fr")
        assert read["terminalCondition"]["state"] == "CONDITION_SUCCEEDED"
        assert read["latestReadyRevision"].startswith(f"{PARENT}/services/web/revisions/web-")
        assert read["traffic"] == [
            {"type": "TRAFFIC_TARGET_ALLOCATION_TYPE_LATEST", "percent": 100}
        ]
        assert len(client.get(f"{RUN}/services").json()["services"]) == 1

    def test_the_url_is_a_deterministic_s3ns_url(self, client):
        uri = client.post(f"{RUN}/services?serviceId=web", json=_service()).json()["response"][
            "uri"
        ]
        assert uri.startswith("https://web-")
        assert uri.endswith(".u-france-east1.s3nsrun.fr")

    def test_update_bumps_the_generation_and_keeps_the_url(self, client):
        created = client.post(f"{RUN}/services?serviceId=web", json=_service()).json()["response"]
        updated = client.patch(f"{RUN}/services/web", json=_service(timeout="60s")).json()
        assert updated["response"]["generation"] == "2"
        assert updated["response"]["uri"] == created["uri"]
        assert client.get(f"{RUN}/services/web").json()["template"]["timeout"] == "60s"

    def test_delete(self, client):
        client.post(f"{RUN}/services?serviceId=web", json=_service())
        assert client.delete(f"{RUN}/services/web").json()["done"] is True
        assert client.get(f"{RUN}/services/web").status_code == 404

    def test_iam(self, client):
        client.post(f"{RUN}/services?serviceId=web", json=_service())
        policy = {"bindings": [{"role": "roles/run.invoker", "members": ["allUsers"]}]}
        client.post(f"{RUN}/services/web:setIamPolicy", json={"policy": policy})
        assert (
            client.get(f"{RUN}/services/web:getIamPolicy").json()["bindings"] == policy["bindings"]
        )

    @pytest.mark.parametrize(
        ("template", "rule"),
        [
            ({"nodeSelector": {"accelerator": "nvidia-l4"}}, "run-accelerator"),
            ({"executionEnvironment": "EXECUTION_ENVIRONMENT_GEN1"}, "run-execution-environment"),
            ({"vpcAccess": {"connector": "projects/p/locations/l/connectors/c"}}, "run-vpc-egress"),
        ],
    )
    def test_template_rules(self, client, template, rule):
        response = client.post(f"{RUN}/services?serviceId=web", json=_service(**template))
        assert _rule(response) == rule

    def test_iap_is_refused(self, client):
        body = {**_service(), "iapEnabled": True}
        assert _rule(client.post(f"{RUN}/services?serviceId=web", json=body)) == "run-iap"

    def test_binary_authorization_is_refused(self, client):
        body = {**_service(), "binaryAuthorization": {"useDefault": True}}
        response = client.post(f"{RUN}/services?serviceId=web", json=body)
        assert _rule(response) == "run-binary-authorization"

    def test_a_long_service_name_is_refused(self, client):
        response = client.post(f"{RUN}/services?serviceId={'a' * 51}", json=_service())
        assert _rule(response) == "run-service-name"

    def test_an_update_cannot_add_a_gpu(self, client):
        client.post(f"{RUN}/services?serviceId=web", json=_service())
        response = client.patch(
            f"{RUN}/services/web", json=_service(nodeSelector={"accelerator": "nvidia-l4"})
        )
        assert _rule(response) == "run-accelerator"

    def test_another_region_is_refused(self, client):
        response = client.post(
            f"/run/v2/projects/{PROJECT}/locations/europe-west9/services?serviceId=web",
            json=_service(),
        )
        assert _rule(response) == "single-region"

    def test_no_vpc_access_is_accepted(self, client):
        body = {"template": {"containers": [{"image": IMAGE}]}}
        assert client.post(f"{RUN}/services?serviceId=web", json=body).status_code == 200


class TestJobs:
    def test_job_round_trip(self, client):
        operation = client.post(f"{RUN}/jobs?jobId=batch", json=_job()).json()
        assert operation["response"]["@type"].endswith("run.v2.Job")
        read = client.get(f"{RUN}/jobs/batch").json()
        assert read["template"]["taskCount"] == 2
        assert read["template"]["template"]["containers"] == [{"image": IMAGE}]
        assert len(client.get(f"{RUN}/jobs").json()["jobs"]) == 1

    def test_run_records_a_succeeded_execution(self, client):
        client.post(f"{RUN}/jobs?jobId=batch", json=_job())
        operation = client.post(f"{RUN}/jobs/batch:run").json()
        assert operation["done"] is True
        executions = client.get(f"{RUN}/jobs/batch/executions").json()["executions"]
        assert len(executions) == 1
        assert executions[0]["succeededCount"] == 2
        assert client.get(f"/run/v2/{executions[0]['name']}").json()["taskCount"] == 2
        job = client.get(f"{RUN}/jobs/batch").json()
        assert job["executionCount"] == 1
        assert job["latestCreatedExecution"]["completionStatus"] == "EXECUTION_SUCCEEDED"

    def test_deleting_a_job_removes_its_executions(self, client):
        client.post(f"{RUN}/jobs?jobId=batch", json=_job())
        client.post(f"{RUN}/jobs/batch:run")
        client.delete(f"{RUN}/jobs/batch")
        client.post(f"{RUN}/jobs?jobId=batch", json=_job())
        assert client.get(f"{RUN}/jobs/batch/executions").json()["executions"] == []

    def test_gen1_job_is_refused(self, client):
        response = client.post(
            f"{RUN}/jobs?jobId=batch", json=_job(executionEnvironment="EXECUTION_ENVIRONMENT_GEN1")
        )
        assert _rule(response) == "run-execution-environment"

    def test_gpu_limit_on_a_job_is_refused(self, client):
        containers = [{"image": IMAGE, "resources": {"limits": {"nvidia.com/gpu": "1"}}}]
        response = client.post(f"{RUN}/jobs?jobId=batch", json=_job(containers=containers))
        assert _rule(response) == "run-accelerator"

    def test_binary_authorization_on_a_job_is_refused(self, client):
        body = {**_job(), "binaryAuthorization": {"useDefault": True}}
        response = client.post(f"{RUN}/jobs?jobId=batch", json=body)
        assert _rule(response) == "run-binary-authorization"

    def test_job_iam(self, client):
        client.post(f"{RUN}/jobs?jobId=batch", json=_job())
        policy = {"bindings": [{"role": "roles/run.invoker", "members": []}]}
        client.post(f"{RUN}/jobs/batch:setIamPolicy", json={"policy": policy})
        assert client.get(f"{RUN}/jobs/batch:getIamPolicy").json()["bindings"] == policy["bindings"]
