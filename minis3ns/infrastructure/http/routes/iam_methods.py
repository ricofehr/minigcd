"""The three IAM custom methods a resource-owning API exposes, registered in one call."""

from __future__ import annotations

from starlette.requests import Request
from starlette.responses import Response

from ....application.payload import as_list
from ....application.services.base import IamPolicyMixin
from ..envelope import json_response
from ..router import Router, read_json


def add_iam_routes(router: Router, version: str, service: IamPolicyMixin) -> None:
    """Register ``:getIamPolicy``, ``:setIamPolicy`` and ``:testIamPermissions``.

    ``getIamPolicy`` answers both verbs: APIs disagree on it (Secret Manager and Cloud Run
    use GET, Service Directory POST), and the Terraform provider follows each API's choice.
    Register these before any catch-all ``{name=**}`` route of the same verb.
    """

    async def get_iam_policy(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_iam_policy(params["resource"]))

    async def set_iam_policy(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.set_iam_policy(params["resource"], body))

    async def test_iam_permissions(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.test_iam_permissions(params["resource"], as_list(body, "permissions"))
        )

    router.add("GET", f"/{version}/{{resource=**}}:getIamPolicy", get_iam_policy)
    router.add("POST", f"/{version}/{{resource=**}}:getIamPolicy", get_iam_policy)
    router.add("POST", f"/{version}/{{resource=**}}:setIamPolicy", set_iam_policy)
    router.add("POST", f"/{version}/{{resource=**}}:testIamPermissions", test_iam_permissions)
