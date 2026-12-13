"""Path-template routing for Google-style REST APIs.

Supports the two shapes the APIs actually use:

``{var}``
    one path segment, e.g. ``/v1/projects/{project}/topics/{topic}``

``{var=**}``
    the rest of the path, e.g. ``/v1/{name=**}:publish`` — needed because resource names
    are themselves slash-separated and appear whole in the URL, often followed by a
    ``:customMethod`` suffix.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from starlette.requests import Request
from starlette.responses import Response

Handler = Callable[[Request, dict[str, str]], Awaitable[Response]]

_VARIABLE = re.compile(r"\{(\w+)(=\*\*)?\}")


def compile_template(template: str) -> re.Pattern[str]:
    pattern = ""
    cursor = 0
    for match in _VARIABLE.finditer(template):
        pattern += re.escape(template[cursor : match.start()])
        name, deep = match.group(1), match.group(2)
        # Non-greedy and colon-tolerant: S3NS project ids contain a colon (``s3ns:demo``),
        # so a segment cannot simply stop at ``:``. Custom-method routes (``…:publish``)
        # are registered first, and the literal suffix drives the split.
        pattern += f"(?P<{name}>.+?)" if deep else f"(?P<{name}>[^/]+?)"
        cursor = match.end()
    pattern += re.escape(template[cursor:])
    return re.compile(f"^{pattern}$")


@dataclass(frozen=True)
class Route:
    method: str
    template: str
    handler: Handler
    pattern: re.Pattern[str]


class Router:
    """Route table for one service. Registration order decides precedence."""

    def __init__(self, service_key: str):
        self.service_key = service_key
        self._routes: list[Route] = []

    def add(self, method: str, template: str, handler: Handler) -> None:
        self._routes.append(
            Route(
                method=method.upper(),
                template=template,
                handler=handler,
                pattern=compile_template(template),
            )
        )

    def get(self, template: str) -> Callable[[Handler], Handler]:
        return self._register("GET", template)

    def post(self, template: str) -> Callable[[Handler], Handler]:
        return self._register("POST", template)

    def put(self, template: str) -> Callable[[Handler], Handler]:
        return self._register("PUT", template)

    def patch(self, template: str) -> Callable[[Handler], Handler]:
        return self._register("PATCH", template)

    def delete(self, template: str) -> Callable[[Handler], Handler]:
        return self._register("DELETE", template)

    def _register(self, method: str, template: str) -> Callable[[Handler], Handler]:
        def decorator(handler: Handler) -> Handler:
            self.add(method, template, handler)
            return handler

        return decorator

    def match(self, method: str, path: str) -> tuple[Handler, dict[str, str]] | None:
        for route in self._routes:
            if route.method != method.upper():
                continue
            found = route.pattern.match(path)
            if found:
                return route.handler, {
                    key: value for key, value in found.groupdict().items() if value is not None
                }
        return None

    @property
    def templates(self) -> list[tuple[str, str]]:
        return [(route.method, route.template) for route in self._routes]


async def read_json(request: Request) -> dict[str, Any]:
    body = await request.body()
    if not body:
        return {}
    import json

    from ...domain.errors import InvalidArgument

    try:
        parsed = json.loads(body)
    except ValueError as error:
        raise InvalidArgument(f"Request body is not valid JSON: {error}") from error
    if not isinstance(parsed, dict):
        raise InvalidArgument("Request body must be a JSON object.")
    return parsed
