"""Cloud Run v2: services, jobs and job executions.

Cloud de Confiance runs Cloud Run without GPUs, IAP, Binary Authorization, Serverless VPC
Access connectors or the first-generation execution environment, and only issues
deterministic ``https://<service>-<project-number>.<region>.s3nsrun.fr`` URLs, which caps a
service name at 50 characters.

No container ever runs. A service reports a ready revision that serves nothing, and
``jobs:run`` records an execution whose tasks have all already succeeded.
"""

from __future__ import annotations

from typing import Any

from ...domain.names import validate_gce_name
from ...domain.operation import done_operation
from ..payload import as_dict, as_dict_list, as_int
from .base import Collection, IamPolicyMixin, ServiceDeps

TYPE_PREFIX = "type.googleapis.com/google.cloud.run.v2."
URL_DOMAIN = "s3nsrun.fr"
"""Cloud de Confiance's replacement for ``run.app``."""

_OUTPUT_ONLY = (
    "name",
    "uid",
    "generation",
    "createTime",
    "updateTime",
    "deleteTime",
    "creator",
    "lastModifier",
    "observedGeneration",
    "terminalCondition",
    "conditions",
    "latestReadyRevision",
    "latestCreatedRevision",
    "trafficStatuses",
    "uri",
    "urls",
    "reconciling",
    "etag",
    "satisfiesPzs",
    "executionCount",
    "latestCreatedExecution",
)
_LATEST = "TRAFFIC_TARGET_ALLOCATION_TYPE_LATEST"


class RunService(IamPolicyMixin):
    """Use cases for run.s3nsapis.fr."""

    def __init__(self, deps: ServiceDeps):
        self.deps = deps
        self.services = Collection(deps.store, "run_services", "Service")
        self.jobs = Collection(deps.store, "run_jobs", "Job")
        self.executions = Collection(deps.store, "run_executions", "Execution")

    # --- services -----------------------------------------------------------------------

    def create_service(
        self, parent: str, service_id: str, project_number: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        validate_gce_name("service", service_id)
        self.deps.parity.check_regional_location(_location(parent))
        self._check_service(service_id, payload)
        name = f"{parent}/services/{service_id}"
        url = f"https://{service_id}-{project_number}.{_location(parent)}.{URL_DOMAIN}"
        service = self._new(name, payload)
        service.update(
            uri=url,
            urls=[url],
            ingress=payload.get("ingress", "INGRESS_TRAFFIC_ALL"),
            launchStage=payload.get("launchStage", "GA"),
            template=_revision_template(as_dict(payload, "template")),
            traffic=as_dict_list(payload, "traffic") or [{"type": _LATEST, "percent": 100}],
        )
        self._ready(service, "services")
        self.services.create(name, service)
        return self._operation(parent, service, "Service")

    def get_service(self, name: str) -> dict[str, Any]:
        return self.services.get(name)

    def list_services(self, parent: str) -> dict[str, Any]:
        return {"services": self.services.list(f"{parent}/services/")}

    def update_service(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Cloud Run v2 updates replace the whole service; there is no field mask."""
        current = self.get_service(name)
        self._check_service(name.rsplit("/", 1)[1], payload)
        service = self._updated(current, payload)
        service["template"] = _revision_template(as_dict(payload, "template"))
        service["traffic"] = as_dict_list(payload, "traffic") or [{"type": _LATEST, "percent": 100}]
        self._ready(service, "services")
        self.services.put(name, service)
        return self._operation(_parent_of(name), service, "Service")

    def delete_service(self, name: str) -> dict[str, Any]:
        service = self.services.delete(name)
        return self._operation(_parent_of(name), service, "Service")

    # --- jobs ---------------------------------------------------------------------------

    def create_job(self, parent: str, job_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        validate_gce_name("job", job_id)
        self.deps.parity.check_regional_location(_location(parent))
        self._check_job(payload)
        name = f"{parent}/jobs/{job_id}"
        job = self._new(name, payload)
        job.update(
            launchStage=payload.get("launchStage", "GA"),
            template=_execution_template(as_dict(payload, "template")),
            executionCount=0,
        )
        self._ready(job, "jobs")
        self.jobs.create(name, job)
        return self._operation(parent, job, "Job")

    def get_job(self, name: str) -> dict[str, Any]:
        return self.jobs.get(name)

    def list_jobs(self, parent: str) -> dict[str, Any]:
        return {"jobs": self.jobs.list(f"{parent}/jobs/")}

    def update_job(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        current = self.get_job(name)
        self._check_job(payload)
        job = self._updated(current, payload)
        job["template"] = _execution_template(as_dict(payload, "template"))
        self._ready(job, "jobs")
        self.jobs.put(name, job)
        return self._operation(_parent_of(name), job, "Job")

    def delete_job(self, name: str) -> dict[str, Any]:
        job = self.jobs.delete(name)
        for execution in self.executions.list(f"{name}/executions/"):
            self.executions.delete(execution["name"])
        return self._operation(_parent_of(name), job, "Job")

    def run_job(self, name: str) -> dict[str, Any]:
        """Record an execution whose tasks have all succeeded; nothing runs."""
        job = self.get_job(name)
        template = job["template"]
        task_count = as_int(template, "taskCount", 1)
        now = self.deps.clock.now_rfc3339()
        execution_name = f"{name}/executions/{name.rsplit('/', 1)[1]}-{self.deps.ids.next_id()[:5]}"
        execution = {
            "name": execution_name,
            "uid": self.deps.ids.next_id(),
            "job": name.rsplit("/", 1)[1],
            "generation": "1",
            "createTime": now,
            "startTime": now,
            "completionTime": now,
            "launchStage": job["launchStage"],
            "taskCount": task_count,
            "parallelism": as_int(template, "parallelism", task_count),
            "template": template["template"],
            "succeededCount": task_count,
            "runningCount": 0,
            "failedCount": 0,
            "cancelledCount": 0,
            "retriedCount": 0,
            "conditions": [_condition("Completed", now)],
            "reconciling": False,
            "etag": self._etag(),
        }
        self.executions.create(execution_name, execution)
        job.update(
            executionCount=job["executionCount"] + 1,
            latestCreatedExecution={
                "name": execution_name,
                "createTime": now,
                "completionTime": now,
                "completionStatus": "EXECUTION_SUCCEEDED",
            },
        )
        self.jobs.put(name, job)
        return self._operation(_parent_of(name), execution, "Execution")

    def get_execution(self, name: str) -> dict[str, Any]:
        return self.executions.get(name)

    def list_executions(self, job_name: str) -> dict[str, Any]:
        self.get_job(job_name)
        return {"executions": self.executions.list(f"{job_name}/executions/")}

    def get_operation(self, name: str) -> dict[str, Any]:
        return done_operation(name, {})

    # --- helpers ------------------------------------------------------------------------

    def _check_service(self, service_id: str, payload: dict[str, Any]) -> None:
        self.deps.parity.check_run_service(service_id, payload)
        self.deps.parity.check_run_resource(payload)
        self.deps.parity.check_run_template(as_dict(payload, "template"))

    def _check_job(self, payload: dict[str, Any]) -> None:
        self.deps.parity.check_run_resource(payload)
        self.deps.parity.check_run_template(as_dict(as_dict(payload, "template"), "template"))

    def _new(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        now = self.deps.clock.now_rfc3339()
        resource = {key: value for key, value in payload.items() if key not in _OUTPUT_ONLY}
        resource.update(
            name=name,
            uid=self.deps.ids.next_id(),
            generation="1",
            createTime=now,
            updateTime=now,
            creator="minis3ns@local",
            lastModifier="minis3ns@local",
        )
        return resource

    def _updated(self, current: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
        resource = {key: value for key, value in payload.items() if key not in _OUTPUT_ONLY}
        kept = {key: current[key] for key in _OUTPUT_ONLY if key in current}
        generation = str(int(current["generation"]) + 1)
        resource.update(kept, generation=generation, updateTime=self.deps.clock.now_rfc3339())
        resource.setdefault("launchStage", current.get("launchStage", "GA"))
        if "uri" in current:
            resource.setdefault("ingress", current["ingress"])
        return resource

    def _ready(self, resource: dict[str, Any], collection: str) -> None:
        """Mark the resource reconciled, with a fresh revision for a service."""
        now = self.deps.clock.now_rfc3339()
        resource.update(
            observedGeneration=resource["generation"],
            terminalCondition=_condition("Ready", now),
            conditions=[],
            reconciling=False,
            etag=self._etag(),
            satisfiesPzs=False,
        )
        if collection == "services":
            short_name = resource["name"].rsplit("/", 1)[1]
            revision = f"{short_name}-{int(resource['generation']):05d}-{self._etag()[1:4]}"
            resource.update(
                latestReadyRevision=f"{resource['name']}/revisions/{revision}",
                latestCreatedRevision=f"{resource['name']}/revisions/{revision}",
                trafficStatuses=[
                    {"type": target.get("type", _LATEST), "percent": target.get("percent", 0)}
                    for target in resource["traffic"]
                ],
            )

    def _operation(self, parent: str, response: dict[str, Any], kind: str) -> dict[str, Any]:
        name = f"{parent}/operations/{self.deps.ids.next_id()}"
        return done_operation(name, response, f"{TYPE_PREFIX}{kind}")

    def _etag(self) -> str:
        return f'"{self.deps.ids.next_id()[:12]}"'


def _revision_template(template: dict[str, Any]) -> dict[str, Any]:
    """Fill the revision template defaults the real API reports."""
    return {"maxInstanceRequestConcurrency": 80, "timeout": "300s", **template}


def _execution_template(template: dict[str, Any]) -> dict[str, Any]:
    """Fill the job template defaults: one task, no retries beyond three, ten minutes."""
    task_template = {"maxRetries": 3, "timeout": "600s", **as_dict(template, "template")}
    return {"taskCount": 1, "parallelism": 0, **template, "template": task_template}


def _condition(kind: str, now: str) -> dict[str, Any]:
    return {"type": kind, "state": "CONDITION_SUCCEEDED", "lastTransitionTime": now}


def _location(parent: str) -> str:
    return parent.rsplit("/", 1)[1]


def _parent_of(name: str) -> str:
    return name.rsplit("/", 2)[0]
