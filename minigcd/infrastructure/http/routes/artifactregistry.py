"""Artifact Registry v1 routes."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable

from starlette.requests import Request
from starlette.responses import Response

from ....domain.errors import NotFound
from ..envelope import json_response
from ..router import Router, read_json

if TYPE_CHECKING:
    from ....context import Context


def build(context: "Context") -> list[Router]:
    router = Router("artifactregistry")
    service = context.artifactregistry

    # --- IAM and sub-collections, before the catch-all resource routes -------------------
    @router.get("/v1/{resource=**}:getIamPolicy")
    async def get_iam_policy(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_iam_policy(params["resource"]))

    @router.post("/v1/{resource=**}:setIamPolicy")
    async def set_iam_policy(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.set_iam_policy(params["resource"], body))

    @router.post("/v1/{resource=**}:testIamPermissions")
    async def test_iam_permissions(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.test_iam_permissions(params["resource"], body.get("permissions", []))
        )

    @router.get("/v1/{parent=**}/dockerImages")
    async def list_docker_images(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_docker_images(params["parent"]))

    @router.get("/v1/{parent=**}/files")
    async def list_files(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_files(params["parent"]))

    @router.post("/v1/{parent=**}/tags")
    async def create_tag(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        tag_id = request.query_params.get("tagId", "")
        return json_response(service.create_tag(params["parent"], tag_id, body))

    @router.get("/v1/{parent=**}/tags")
    async def list_tags(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_tags(params["parent"]))

    @router.post("/v1/{parent=**}/versions")
    async def create_version(request: Request, params: dict[str, str]) -> Response:
        version_id = request.query_params.get("versionId", "")
        return json_response(service.create_version(params["parent"], version_id))

    @router.get("/v1/{parent=**}/versions")
    async def list_versions(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_versions(params["parent"]))

    @router.post("/v1/{parent=**}/packages")
    async def create_package(request: Request, params: dict[str, str]) -> Response:
        package_id = request.query_params.get("packageId", "")
        return json_response(service.create_package(params["parent"], package_id))

    @router.get("/v1/{parent=**}/packages")
    async def list_packages(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_packages(params["parent"]))

    # --- repositories -------------------------------------------------------------------
    @router.post("/v1/projects/{project}/locations/{location}/repositories")
    async def create_repository(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        context.ensure_project(params["project"])
        # The Terraform provider sends ``repository_id``; the client libraries send
        # ``repositoryId``. Real Artifact Registry accepts both, so this has to as well.
        repository_id = request.query_params.get("repositoryId") or request.query_params.get(
            "repository_id", ""
        )
        return json_response(
            service.create_repository(params["project"], params["location"], repository_id, body)
        )

    @router.get("/v1/projects/{project}/locations/{location}/repositories")
    async def list_repositories(request: Request, params: dict[str, str]) -> Response:
        del request
        parent = f"projects/{params['project']}/locations/{params['location']}"
        return json_response(service.list_repositories(parent))

    # --- catch-all get, patch and delete, dispatched on the trailing collection ----------
    @router.get("/v1/{name=**}")
    async def get_resource(request: Request, params: dict[str, str]) -> Response:
        del request
        name = params["name"]
        getters = {
            "repositories": service.get_repository,
            "packages": service.get_package,
            "versions": service.get_version,
            "tags": service.get_tag,
        }
        return json_response(_dispatch(getters, name)(name))

    @router.patch("/v1/{name=**}")
    async def patch_resource(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        name = params["name"]
        if _collection_of(name) == "tags":
            return json_response(service.patch_tag(name, body))
        return json_response(service.patch_repository(name, body))

    @router.delete("/v1/{name=**}")
    async def delete_resource(request: Request, params: dict[str, str]) -> Response:
        del request
        name = params["name"]
        deleters = {
            "repositories": service.delete_repository,
            "packages": service.delete_package,
            "versions": service.delete_version,
            "tags": service.delete_tag,
        }
        return json_response(_dispatch(deleters, name)(name))

    return [router]


def _dispatch(handlers: dict[str, Callable[[str], Any]], name: str) -> Callable[[str], Any]:
    handler = handlers.get(_collection_of(name))
    if handler is None:
        raise NotFound(f"{name!r} is not an Artifact Registry resource.")
    return handler


def _collection_of(name: str) -> str:
    """``projects/p/locations/l/repositories/r`` -> ``repositories``."""
    parts = name.strip("/").split("/")
    return parts[-2] if len(parts) >= 2 else ""
