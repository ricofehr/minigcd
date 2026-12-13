"""Storage Transfer Service v1: transfer jobs and agent pools.

Cloud de Confiance moves data from Cloud Storage, from POSIX file systems through agents, and
from S3-compatible storage through agents. Azure Blob Storage, URL lists, agentless Amazon S3
and event-driven transfers are refused. No transfer ever runs and no data is copied.

Transfer jobs are top-level resources (``transferJobs/<id>``) that carry their project in a
``projectId`` field rather than in the path; deleting one means patching its status to
``DELETED``, after which it no longer lists.
"""

from __future__ import annotations

import json
from typing import Any

from ...domain.errors import InvalidArgument, NotFound
from ...domain.names import validate_gce_name, validate_token_id
from ..payload import apply_update_mask, as_dict, as_str
from .base import Collection, ServiceDeps

ENABLED, DELETED = "ENABLED", "DELETED"
_JOB_OUTPUT_ONLY = ("creationTime", "lastModificationTime", "deletionTime")
_POOL_OUTPUT_ONLY = ("name", "state")


class StorageTransferService:
    """Use cases for storagetransfer.s3nsapis.fr."""

    def __init__(self, deps: ServiceDeps):
        self.deps = deps
        self.jobs = Collection(deps.store, "storagetransfer_jobs", "Transfer job")
        self.pools = Collection(deps.store, "storagetransfer_pools", "Agent pool")

    # --- transfer jobs ------------------------------------------------------------------

    def create_job(self, payload: dict[str, Any]) -> dict[str, Any]:
        project_id = self._project(payload)
        self.deps.parity.check_transfer_job(payload)
        name = as_str(payload, "name") or f"transferJobs/{self.deps.ids.next_id()[:20]}"
        job_id = name.removeprefix("transferJobs/")
        if job_id == name:
            raise InvalidArgument(f"Transfer job name {name!r} must start with 'transferJobs/'.")
        validate_token_id("transfer job", job_id)
        now = self.deps.clock.now_rfc3339()
        job = {key: value for key, value in payload.items() if key not in _JOB_OUTPUT_ONLY}
        job.update(
            name=name,
            projectId=project_id,
            status=as_str(payload, "status", ENABLED),
            creationTime=now,
            lastModificationTime=now,
        )
        return self.jobs.create(name, job)

    def get_job(self, name: str, project_id: str) -> dict[str, Any]:
        """The real API scopes every job read to a project, so ``projectId`` is required."""
        if not project_id:
            raise InvalidArgument("Query parameter 'projectId' is required.")
        job = self.jobs.get(name)
        if job["projectId"] != project_id:
            raise NotFound(f"Transfer job {name!r} not found in project {project_id!r}.")
        return job

    def list_jobs(self, filter_json: str) -> dict[str, Any]:
        try:
            criteria = json.loads(filter_json) if filter_json else {}
        except ValueError as error:
            raise InvalidArgument(f"Invalid filter {filter_json!r}: {error}") from error
        project_id = as_str(criteria, "projectId")
        if not project_id:
            raise InvalidArgument("The filter must name a 'projectId'.")
        jobs = [
            job
            for job in self.jobs.list("transferJobs/")
            if job["projectId"] == project_id and job["status"] != DELETED
        ]
        return {"transferJobs": jobs}

    def patch_job(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        """``PATCH transferJobs/<id>`` wraps the job: ``{projectId, transferJob, ...FieldMask}``."""
        job = self.get_job(name, self._project(payload))
        update = {
            key: value
            for key, value in as_dict(payload, "transferJob").items()
            if key not in (*_JOB_OUTPUT_ONLY, "name", "projectId")
        }
        patched = apply_update_mask(
            job,
            update,
            as_str(payload, "updateTransferJobFieldMask"),
            (*_JOB_OUTPUT_ONLY, "name", "projectId"),
        )
        patched.setdefault("status", ENABLED)
        self.deps.parity.check_transfer_job(patched)
        now = self.deps.clock.now_rfc3339()
        patched["lastModificationTime"] = now
        if patched.get("status") == DELETED:
            patched["deletionTime"] = now
        return self.jobs.put(name, patched)

    def delete_job(self, name: str, project_id: str) -> dict[str, Any]:
        job = self.get_job(name, project_id)
        now = self.deps.clock.now_rfc3339()
        self.jobs.put(name, {**job, "status": DELETED, "deletionTime": now})
        return {}

    def _project(self, payload: dict[str, Any]) -> str:
        project_id = as_str(payload, "projectId")
        if not project_id:
            raise InvalidArgument("Field 'projectId' is required.")
        self.deps.parity.check_project_id(project_id)
        return project_id

    # --- agent pools --------------------------------------------------------------------

    def create_pool(self, project_id: str, pool_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        validate_gce_name("agent pool", pool_id)
        name = f"projects/{project_id}/agentPools/{pool_id}"
        pool = {key: value for key, value in payload.items() if key not in _POOL_OUTPUT_ONLY}
        return self.pools.create(name, {**pool, "name": name, "state": "CREATED"})

    def get_pool(self, name: str) -> dict[str, Any]:
        return self.pools.get(name)

    def list_pools(self, project_id: str) -> dict[str, Any]:
        return {"agentPools": self.pools.list(f"projects/{project_id}/agentPools/")}

    def patch_pool(self, name: str, payload: dict[str, Any], update_mask: str) -> dict[str, Any]:
        body = {key: value for key, value in payload.items() if key not in _POOL_OUTPUT_ONLY}
        return self.pools.put(
            name, apply_update_mask(self.get_pool(name), body, update_mask, _POOL_OUTPUT_ONLY)
        )

    def delete_pool(self, name: str) -> dict[str, Any]:
        self.pools.delete(name)
        return {}
