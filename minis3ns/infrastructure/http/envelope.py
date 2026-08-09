"""The Google JSON wire format: error envelope and responses."""

from __future__ import annotations

from typing import Any

from starlette.responses import JSONResponse, Response

from ...domain.errors import ApiError, S3nsUnsupported


def json_response(payload: Any, status_code: int = 200) -> Response:
    return JSONResponse(payload, status_code=status_code)


def error_payload(error: ApiError) -> dict[str, Any]:
    """The shape every Google API returns on failure, which clients parse for ``status``."""
    detail: dict[str, Any] = {
        "code": error.http_code,
        "message": error.message,
        "status": error.status,
        "errors": [
            {
                "message": error.message,
                "domain": error.domain,
                "reason": error.reason,
            }
        ],
    }
    if isinstance(error, S3nsUnsupported):
        detail["details"] = [
            {
                "@type": "type.googleapis.com/minis3ns.ParityViolation",
                "rule": error.rule,
                "documentation": "https://documentation.s3ns.fr/docs/overview/tpc-key-differences",
            }
        ]
    return {"error": detail}


def error_response(error: ApiError) -> Response:
    return JSONResponse(error_payload(error), status_code=error.http_code)
