"""Google API error taxonomy.

Every failure surfaces as one of these; the HTTP and gRPC adapters translate them into the
Google JSON error envelope and ``google.rpc.Status`` respectively.
"""

from __future__ import annotations


class ApiError(Exception):
    """Base for anything the emulator reports to a client."""

    http_code = 500
    status = "INTERNAL"
    reason = "internal"

    def __init__(self, message: str, *, domain: str = "global"):
        super().__init__(message)
        self.message = message
        self.domain = domain


class InvalidArgument(ApiError):
    http_code = 400
    status = "INVALID_ARGUMENT"
    reason = "invalid"


class Unauthenticated(ApiError):
    http_code = 401
    status = "UNAUTHENTICATED"
    reason = "unauthorized"


class PermissionDenied(ApiError):
    http_code = 403
    status = "PERMISSION_DENIED"
    reason = "forbidden"


class NotFound(ApiError):
    http_code = 404
    status = "NOT_FOUND"
    reason = "notFound"


class AlreadyExists(ApiError):
    http_code = 409
    status = "ALREADY_EXISTS"
    reason = "duplicate"


class FailedPrecondition(ApiError):
    http_code = 400
    status = "FAILED_PRECONDITION"
    reason = "failedPrecondition"


class NotImplementedYet(ApiError):
    http_code = 501
    status = "UNIMPLEMENTED"
    reason = "notImplemented"


class S3nsUnsupported(FailedPrecondition):
    """The request is valid on Google Cloud but would fail on Cloud de Confiance.

    This is the emulator's reason to exist: surface the divergence locally instead of at
    deploy time. Raised by the parity rules in ``minis3ns.application.parity``.
    """

    reason = "s3nsUnsupported"

    def __init__(self, message: str, *, rule: str):
        super().__init__(message, domain="minis3ns.parity")
        self.rule = rule
