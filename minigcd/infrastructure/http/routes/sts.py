"""Security Token Service routes, plus the oauth2 token endpoint credentials flows use."""

from __future__ import annotations

from typing import TYPE_CHECKING
from urllib.parse import parse_qsl

from starlette.requests import Request
from starlette.responses import Response

from ..envelope import json_response
from ..router import Router, read_json

if TYPE_CHECKING:
    from ....context import Context


def build(context: "Context") -> list[Router]:
    router = Router("sts")
    service = context.sts

    @router.post("/v1/token")
    async def exchange(request: Request, params: dict[str, str]) -> Response:
        del params
        return json_response(service.exchange_token(await _payload(request)))

    @router.post("/v1/introspect")
    async def introspect(request: Request, params: dict[str, str]) -> Response:
        del params
        return json_response(service.introspect(await _payload(request)))

    @router.post("/token")
    async def oauth2_token(request: Request, params: dict[str, str]) -> Response:
        del request, params
        return json_response(service.issue_oauth2_token())

    return [router]


async def _payload(request: Request) -> dict:
    """STS accepts JSON and form encoding; gcloud and the client libraries differ.

    Form bodies are decoded here rather than through ``request.form()`` so the emulator
    does not need ``python-multipart`` for what is a plain urlencoded body.
    """
    content_type = request.headers.get("content-type", "")
    if "application/x-www-form-urlencoded" in content_type:
        body = (await request.body()).decode("utf-8")
        return dict(parse_qsl(body))
    return await read_json(request)
