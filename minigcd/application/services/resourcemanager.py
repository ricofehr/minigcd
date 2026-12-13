"""Resource Manager v3: projects and folders, with the S3NS ``s3ns:`` project prefix."""

from __future__ import annotations

from typing import Any

from ...domain.errors import AlreadyExists, InvalidArgument, NotFound
from ...domain.names import validate_project_id
from ...domain.universe import strip_project_prefix
from .base import IamPolicyMixin, ServiceDeps

PROJECTS = "projects"
FOLDERS = "folders"


class ResourceManagerService(IamPolicyMixin):
    def __init__(self, deps: ServiceDeps):
        self.deps = deps

    # --- projects -----------------------------------------------------------------------
    def create_project(self, payload: dict[str, Any]) -> dict[str, Any]:
        project_id = payload.get("projectId") or payload.get("project_id")
        if not project_id:
            raise InvalidArgument("Field 'projectId' is required.")
        validate_project_id(project_id)
        self.deps.parity.check_project_id(project_id)

        if self.deps.store.get(PROJECTS, project_id) is not None:
            raise AlreadyExists(f"Project {project_id!r} already exists.")

        now = self.deps.clock.now_rfc3339()
        project = {
            "name": f"projects/{project_id}",
            "projectId": project_id,
            "projectNumber": self._project_number(project_id),
            "displayName": payload.get("displayName", strip_project_prefix(project_id)),
            "state": "ACTIVE",
            "parent": payload.get("parent", ""),
            "labels": payload.get("labels", {}),
            "createTime": now,
            "updateTime": now,
            "etag": self.deps.ids.next_id()[:8],
        }
        self.deps.store.put(PROJECTS, project_id, project)
        return project

    def get_project(self, project_id: str) -> dict[str, Any]:
        project = self.deps.store.get(PROJECTS, project_id)
        if project is None:
            raise NotFound(f"Project {project_id!r} not found.")
        return project

    def ensure_project(self, project_id: str) -> dict[str, Any]:
        """Auto-create on first use.

        A local emulator that refuses every call until the developer bootstraps a project
        is friction with no fidelity gain, so unknown projects are created on demand — but
        the parity rules still run, so a missing ``s3ns:`` prefix is still an error.
        """
        existing = self.deps.store.get(PROJECTS, project_id)
        if existing is not None:
            return existing
        return self.create_project({"projectId": project_id})

    def list_projects(self, parent: str = "") -> list[dict[str, Any]]:
        projects = [value for _, value in self.deps.store.scan(PROJECTS)]
        if parent:
            projects = [p for p in projects if p.get("parent") == parent]
        return projects

    def update_project(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        project = self.get_project(project_id)
        for field in ("displayName", "labels", "parent"):
            if field in payload:
                project[field] = payload[field]
        project["updateTime"] = self.deps.clock.now_rfc3339()
        self.deps.store.put(PROJECTS, project_id, project)
        return project

    def delete_project(self, project_id: str) -> dict[str, Any]:
        project = self.get_project(project_id)
        project["state"] = "DELETE_REQUESTED"
        project["updateTime"] = self.deps.clock.now_rfc3339()
        self.deps.store.put(PROJECTS, project_id, project)
        return project

    # --- folders ------------------------------------------------------------------------
    def create_folder(self, payload: dict[str, Any]) -> dict[str, Any]:
        folder_id = self.deps.ids.next_id()[:12]
        now = self.deps.clock.now_rfc3339()
        folder = {
            "name": f"folders/{folder_id}",
            "parent": payload.get("parent", ""),
            "displayName": payload.get("displayName", folder_id),
            "state": "ACTIVE",
            "createTime": now,
            "updateTime": now,
            "etag": self.deps.ids.next_id()[:8],
        }
        self.deps.store.put(FOLDERS, folder_id, folder)
        return folder

    def get_folder(self, folder_id: str) -> dict[str, Any]:
        folder = self.deps.store.get(FOLDERS, folder_id)
        if folder is None:
            raise NotFound(f"Folder {folder_id!r} not found.")
        return folder

    def list_folders(self, parent: str = "") -> list[dict[str, Any]]:
        folders = [value for _, value in self.deps.store.scan(FOLDERS)]
        if parent:
            folders = [f for f in folders if f.get("parent") == parent]
        return folders

    def delete_folder(self, folder_id: str) -> dict[str, Any]:
        folder = self.get_folder(folder_id)
        folder["state"] = "DELETE_REQUESTED"
        self.deps.store.put(FOLDERS, folder_id, folder)
        return folder

    def _project_number(self, project_id: str) -> str:
        """Stable synthetic project number, so repeated runs produce the same value."""
        digest = sum(ord(char) * (index + 1) for index, char in enumerate(project_id))
        return str(100000000000 + digest % 899999999999)
