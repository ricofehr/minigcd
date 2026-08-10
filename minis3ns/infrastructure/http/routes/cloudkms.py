"""Cloud KMS v1 routes.

KMS resource names nest four collections deep
(``projects/p/locations/l/keyRings/r/cryptoKeys/k/cryptoKeyVersions/1``), so the templates use
``{name=**}`` and let the literal suffix — ``:encrypt``, ``/cryptoKeys``, ``/publicKey`` — do
the disambiguating. Registration order is what makes that work: every custom method and every
collection route is registered before the catch-all get/patch.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.requests import Request
from starlette.responses import Response

from ....domain.errors import NotFound
from ..envelope import json_response
from ..router import Router, read_json

if TYPE_CHECKING:
    from ....context import Context


def build(context: "Context") -> list[Router]:
    router = Router("cloudkms")
    service = context.cloudkms

    # --- custom methods -----------------------------------------------------------------
    @router.post("/v1/projects/{project}/locations/{location}:generateRandomBytes")
    async def generate_random_bytes(request: Request, params: dict[str, str]) -> Response:
        del request, params
        return json_response(service.generate_random_bytes())

    @router.post("/v1/{name=**}:encrypt")
    async def encrypt(request: Request, params: dict[str, str]) -> Response:
        return json_response(service.encrypt(params["name"], await read_json(request)))

    @router.post("/v1/{name=**}:decrypt")
    async def decrypt(request: Request, params: dict[str, str]) -> Response:
        return json_response(service.decrypt(params["name"], await read_json(request)))

    @router.post("/v1/{name=**}:asymmetricSign")
    async def asymmetric_sign(request: Request, params: dict[str, str]) -> Response:
        return json_response(service.asymmetric_sign(params["name"], await read_json(request)))

    @router.post("/v1/{name=**}:asymmetricDecrypt")
    async def asymmetric_decrypt(request: Request, params: dict[str, str]) -> Response:
        return json_response(service.asymmetric_decrypt(params["name"], await read_json(request)))

    @router.post("/v1/{name=**}:destroy")
    async def destroy(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.destroy_crypto_key_version(params["name"]))

    @router.post("/v1/{name=**}:restore")
    async def restore(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.restore_crypto_key_version(params["name"]))

    @router.post("/v1/{name=**}:updatePrimaryVersion")
    async def update_primary_version(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.update_primary_version(params["name"], body.get("cryptoKeyVersionId", ""))
        )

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

    @router.get("/v1/{name=**}/publicKey")
    async def get_public_key(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_public_key(params["name"]))

    # --- collections --------------------------------------------------------------------
    @router.post("/v1/projects/{project}/locations/{location}/keyRings")
    async def create_key_ring(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        context.ensure_project(params["project"])
        return json_response(
            service.create_key_ring(
                params["project"],
                params["location"],
                request.query_params.get("keyRingId", ""),
                body,
            )
        )

    @router.get("/v1/projects/{project}/locations/{location}/keyRings")
    async def list_key_rings(request: Request, params: dict[str, str]) -> Response:
        del request
        parent = f"projects/{params['project']}/locations/{params['location']}"
        return json_response(service.list_key_rings(parent))

    @router.post("/v1/{parent=**}/cryptoKeys")
    async def create_crypto_key(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        skip = request.query_params.get("skipInitialVersionCreation", "").lower() == "true"
        return json_response(
            service.create_crypto_key(
                params["parent"], request.query_params.get("cryptoKeyId", ""), body, skip
            )
        )

    @router.get("/v1/{parent=**}/cryptoKeys")
    async def list_crypto_keys(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_crypto_keys(params["parent"]))

    @router.post("/v1/{parent=**}/cryptoKeyVersions")
    async def create_crypto_key_version(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.create_crypto_key_version(params["parent"], body))

    @router.get("/v1/{parent=**}/cryptoKeyVersions")
    async def list_crypto_key_versions(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_crypto_key_versions(params["parent"]))

    @router.get("/v1/projects/{project}/locations")
    async def list_locations(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.list_locations(params["project"]))

    # --- catch-all get and patch, dispatched on the trailing collection ------------------
    @router.get("/v1/{name=**}")
    async def get_resource(request: Request, params: dict[str, str]) -> Response:
        del request
        name = params["name"]
        collection = _collection_of(name)
        if collection == "keyRings":
            return json_response(service.get_key_ring(name))
        if collection == "cryptoKeys":
            return json_response(service.get_crypto_key(name))
        if collection == "cryptoKeyVersions":
            return json_response(service.get_crypto_key_version(name))
        raise NotFound(f"{name!r} is not a Cloud KMS resource.")

    @router.patch("/v1/{name=**}")
    async def patch_resource(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        name = params["name"]
        if _collection_of(name) == "cryptoKeyVersions":
            return json_response(service.patch_crypto_key_version(name, body))
        return json_response(service.patch_crypto_key(name, body))

    return [router]


def _collection_of(name: str) -> str:
    """``projects/p/locations/l/keyRings/r`` -> ``keyRings``."""
    parts = name.strip("/").split("/")
    return parts[-2] if len(parts) >= 2 else ""
