"""Artifact Registry v1 — control plane only.

Repositories, packages, versions, tags and files are all real resources here, but the Docker
Registry v2 blob protocol is not implemented: **``docker push`` will not work**. That is the
same boundary Compute Engine draws at "the VM does not boot" — what a local dev loop needs
from Artifact Registry is that Terraform can create a repository and that IAM bindings and
repository URIs come out right.

Cloud de Confiance narrows the product considerably: four formats instead of a dozen, remote
and virtual repositories for Docker and NPM only, no cleanup policies, no vulnerability
scanning, and a different registry domain (``s3nsregistry.fr``, not ``pkg.dev``).
https://documentation.s3ns.fr/artifact-registry/docs/tpc-differences
"""

from __future__ import annotations

from typing import Any

from ...domain.errors import AlreadyExists, InvalidArgument, NotFound
from ...domain.names import validate_gce_name
from ...domain.operation import done_operation
from ...domain.universe import strip_project_prefix
from ..payload import as_dict, as_enum, as_str
from .base import IamPolicyMixin, ServiceDeps

REPOSITORIES = "ar_repositories"
PACKAGES = "ar_packages"
VERSIONS = "ar_versions"
TAGS = "ar_tags"
FILES = "ar_files"

REGISTRY_DOMAIN = "s3nsregistry.fr"
"""Cloud de Confiance serves artifacts from its own domain, not ``pkg.dev``."""

STANDARD_MODE = "STANDARD_REPOSITORY"
DEFAULT_FORMAT = "DOCKER"

# ``google-cloud-artifact-registry`` asks for ``$alt=json;enum-encoding=int``, so these arrive
# as numbers. See :func:`minis3ns.application.payload.as_enum`.
FORMAT_BY_NUMBER = {
    1: "DOCKER",
    2: "MAVEN",
    3: "NPM",
    5: "APT",
    6: "YUM",
    8: "PYTHON",
    9: "KFP",
    10: "GO",
    11: "GENERIC",
    12: "RUBY",
}

MODE_BY_NUMBER = {1: "STANDARD_REPOSITORY", 2: "VIRTUAL_REPOSITORY", 3: "REMOTE_REPOSITORY"}

_MODE_CONFIGS = {
    "REMOTE_REPOSITORY": "remoteRepositoryConfig",
    "VIRTUAL_REPOSITORY": "virtualRepositoryConfig",
}
"""The config block each non-standard mode requires, and that no other mode accepts."""


class ArtifactRegistryService(IamPolicyMixin):
    """Use cases for artifactregistry.s3nsapis.fr."""

    def __init__(self, deps: ServiceDeps):
        self.deps = deps

    # --- repositories -------------------------------------------------------------------

    def create_repository(
        self, project_id: str, location: str, repository_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        self.deps.parity.check_location(location)
        if not repository_id:
            raise InvalidArgument("Query parameter 'repositoryId' is required.")
        validate_gce_name("repository", repository_id)

        repository_format = as_enum(payload, "format", FORMAT_BY_NUMBER, DEFAULT_FORMAT).upper()
        self.deps.parity.check_repository_format(repository_format)
        mode = as_enum(payload, "mode", MODE_BY_NUMBER, STANDARD_MODE).upper()
        self.deps.parity.check_repository_mode(repository_format, mode)
        _require_mode_config(mode, payload)
        self.deps.parity.check_cleanup_policies(payload.get("cleanupPolicies"))

        name = self._name(project_id, location, repository_id)
        if self.deps.store.get(REPOSITORIES, name) is not None:
            raise AlreadyExists(f"Repository {name!r} already exists.")

        now = self.deps.clock.now_rfc3339()
        repository = {
            "name": name,
            "format": repository_format,
            "mode": mode,
            "description": as_str(payload, "description"),
            "labels": as_dict(payload, "labels"),
            "kmsKeyName": as_str(payload, "kmsKeyName"),
            "createTime": now,
            "updateTime": now,
            "sizeBytes": "0",
            "satisfiesPzs": True,
            "satisfiesPzi": True,
            "registryUri": self.registry_uri(
                project_id, location, repository_id, repository_format
            ),
        }
        # Only when the caller sent it: a dockerConfig block the configuration never declared
        # is permanent `tofu plan` drift, because the provider reads it back and finds a block
        # it cannot account for.
        if repository_format == "DOCKER" and "dockerConfig" in payload:
            docker = as_dict(payload, "dockerConfig")
            repository["dockerConfig"] = {"immutableTags": bool(docker.get("immutableTags"))}
        for config in _MODE_CONFIGS.values():
            if config in payload:
                repository[config] = as_dict(payload, config)
        self.deps.store.put(REPOSITORIES, name, repository)
        return _done(name, repository)

    def get_repository(self, name: str) -> dict[str, Any]:
        repository = self.deps.store.get(REPOSITORIES, name)
        if repository is None:
            raise NotFound(f"Repository {name!r} not found.")
        return repository

    def list_repositories(self, parent: str) -> dict[str, Any]:
        return {
            "repositories": [
                repository
                for _, repository in self.deps.store.scan(REPOSITORIES, f"{parent}/repositories/")
            ]
        }

    def patch_repository(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        repository = self.get_repository(name)
        self.deps.parity.check_cleanup_policies(payload.get("cleanupPolicies"))
        for field in (
            "description",
            "labels",
            "kmsKeyName",
            "dockerConfig",
            "remoteRepositoryConfig",
            "virtualRepositoryConfig",
        ):
            if field in payload:
                repository[field] = payload[field]
        repository["updateTime"] = self.deps.clock.now_rfc3339()
        self.deps.store.put(REPOSITORIES, name, repository)
        return repository

    def delete_repository(self, name: str) -> dict[str, Any]:
        self.get_repository(name)
        self.deps.store.delete(REPOSITORIES, name)
        for collection in (PACKAGES, VERSIONS, TAGS, FILES):
            for key, _ in list(self.deps.store.scan(collection, f"{name}/")):
                self.deps.store.delete(collection, key)
        return _done(name, {})

    def registry_uri(
        self, project_id: str, location: str, repository_id: str, repository_format: str
    ) -> str:
        """``u-france-east1-docker.s3nsregistry.fr/demo-project/my-repo``, per format host."""
        return (
            f"{location}-{repository_format.lower()}.{REGISTRY_DOMAIN}/"
            f"{strip_project_prefix(project_id)}/{repository_id}"
        )

    # --- packages, versions, tags and files ---------------------------------------------

    def create_package(self, parent: str, package_id: str) -> dict[str, Any]:
        """Not a real API method — the control plane needs a way to seed a package.

        Real Artifact Registry creates packages as a side effect of a push, which this
        emulator does not implement. Exposed only through the emulator's own routes so tests
        can exercise listing, tagging and deletion.
        """
        self.get_repository(parent)
        name = f"{parent}/packages/{package_id}"
        now = self.deps.clock.now_rfc3339()
        package = {"name": name, "displayName": package_id, "createTime": now, "updateTime": now}
        self.deps.store.put(PACKAGES, name, package)
        return package

    def get_package(self, name: str) -> dict[str, Any]:
        package = self.deps.store.get(PACKAGES, name)
        if package is None:
            raise NotFound(f"Package {name!r} not found.")
        return package

    def list_packages(self, parent: str) -> dict[str, Any]:
        return {
            "packages": [
                package for _, package in self.deps.store.scan(PACKAGES, f"{parent}/packages/")
            ]
        }

    def delete_package(self, name: str) -> dict[str, Any]:
        self.get_package(name)
        self.deps.store.delete(PACKAGES, name)
        return _done(name, {})

    def create_version(self, parent: str, version_id: str) -> dict[str, Any]:
        self.get_package(parent)
        name = f"{parent}/versions/{version_id}"
        now = self.deps.clock.now_rfc3339()
        version = {"name": name, "createTime": now, "updateTime": now, "metadata": {}}
        self.deps.store.put(VERSIONS, name, version)
        return version

    def get_version(self, name: str) -> dict[str, Any]:
        version = self.deps.store.get(VERSIONS, name)
        if version is None:
            raise NotFound(f"Version {name!r} not found.")
        return version

    def list_versions(self, parent: str) -> dict[str, Any]:
        return {
            "versions": [
                version for _, version in self.deps.store.scan(VERSIONS, f"{parent}/versions/")
            ]
        }

    def delete_version(self, name: str) -> dict[str, Any]:
        self.get_version(name)
        self.deps.store.delete(VERSIONS, name)
        return _done(name, {})

    def create_tag(self, parent: str, tag_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.get_package(parent)
        if not tag_id:
            raise InvalidArgument("Query parameter 'tagId' is required.")
        name = f"{parent}/tags/{tag_id}"
        if self.deps.store.get(TAGS, name) is not None:
            raise AlreadyExists(f"Tag {name!r} already exists.")
        tag = {"name": name, "version": as_str(payload, "version")}
        self.deps.store.put(TAGS, name, tag)
        return tag

    def get_tag(self, name: str) -> dict[str, Any]:
        tag = self.deps.store.get(TAGS, name)
        if tag is None:
            raise NotFound(f"Tag {name!r} not found.")
        return tag

    def list_tags(self, parent: str) -> dict[str, Any]:
        return {"tags": [tag for _, tag in self.deps.store.scan(TAGS, f"{parent}/tags/")]}

    def patch_tag(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        tag = self.get_tag(name)
        if "version" in payload:
            tag["version"] = as_str(payload, "version")
        self.deps.store.put(TAGS, name, tag)
        return tag

    def delete_tag(self, name: str) -> dict[str, Any]:
        self.get_tag(name)
        self.deps.store.delete(TAGS, name)
        return {}

    def list_files(self, parent: str) -> dict[str, Any]:
        return {"files": [file for _, file in self.deps.store.scan(FILES, f"{parent}/files/")]}

    def list_docker_images(self, parent: str) -> dict[str, Any]:
        """Derived from the stored versions rather than kept as a separate collection."""
        repository = self.get_repository(parent)
        if repository["format"] != "DOCKER":
            return {"dockerImages": []}
        images = []
        for _, version in self.deps.store.scan(VERSIONS, f"{parent}/packages/"):
            package, _, digest = version["name"].rpartition("/versions/")
            images.append(
                {
                    "name": version["name"],
                    "uri": f"{repository['registryUri']}/{package.rsplit('/', 1)[-1]}@{digest}",
                    "tags": [
                        tag["name"].rsplit("/", 1)[-1]
                        for _, tag in self.deps.store.scan(TAGS, f"{package}/tags/")
                        if tag.get("version") == version["name"]
                    ],
                    "imageSizeBytes": "0",
                    "uploadTime": version["createTime"],
                    "mediaType": "application/vnd.docker.distribution.manifest.v2+json",
                }
            )
        return {"dockerImages": images}

    # --- helpers ------------------------------------------------------------------------

    def _name(self, project_id: str, location: str, repository_id: str) -> str:
        return f"projects/{project_id}/locations/{location}/repositories/{repository_id}"


def _done(name: str, response: dict[str, Any]) -> dict[str, Any]:
    """Artifact Registry mutations return an Operation; the emulator's are already finished."""
    return done_operation(f"{name}/operations/done", response)


def _require_mode_config(mode: str, payload: dict[str, Any]) -> None:
    """A remote or virtual repository needs its config block, and no other mode takes one."""
    for config_mode, config in _MODE_CONFIGS.items():
        if mode == config_mode and config not in payload:
            raise InvalidArgument(f"A {mode} repository requires '{config}'.")
        if mode != config_mode and config in payload:
            raise InvalidArgument(f"'{config}' is only valid on a {config_mode} repository.")
