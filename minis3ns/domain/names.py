"""Resource-name parsing and validation.

GCP resource names are structured strings (``projects/p/topics/t``) and most API errors in
practice come from getting them wrong, so the parsing lives in the domain.
"""

from __future__ import annotations

import re

from .errors import InvalidArgument
from .universe import PROJECT_PREFIX, strip_project_prefix

_PROJECT_ID = re.compile(r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")
_RESOURCE_ID = re.compile(r"^[A-Za-z][\w.~+%-]{2,254}$")
_BUCKET = re.compile(r"^[a-z0-9][a-z0-9._-]{1,61}[a-z0-9]$")
_BIGQUERY_ID = re.compile(r"^\w{1,1024}$")
_GCE_NAME = re.compile(r"^[a-z]([-a-z0-9]{0,61}[a-z0-9])?$")


def validate_project_id(project_id: str) -> str:
    """Accept ``s3ns:demo-project`` or ``demo-project``; the parity rules decide on the prefix."""
    bare = strip_project_prefix(project_id)
    if not _PROJECT_ID.match(bare):
        raise InvalidArgument(
            f"Invalid project id {project_id!r}: expected 6-30 lowercase letters, digits or "
            f"hyphens, optionally prefixed with {PROJECT_PREFIX!r}."
        )
    return project_id


def validate_resource_id(kind: str, value: str) -> str:
    if not _RESOURCE_ID.match(value):
        raise InvalidArgument(f"Invalid {kind} id {value!r}.")
    return value


def validate_bucket_name(name: str) -> str:
    if not _BUCKET.match(name) or ".." in name:
        raise InvalidArgument(
            f"Invalid bucket name {name!r}: 3-63 characters, lowercase letters, digits, "
            "hyphens, underscores and dots."
        )
    return name


def validate_gce_name(kind: str, value: str) -> str:
    """The naming rule Compute Engine and GKE share.

    ``[a-z]([-a-z0-9]*[a-z0-9])?``, up to 63 characters — notably *one* character is legal,
    unlike the service-account rule, so this cannot reuse :func:`validate_resource_id`.
    """
    if not isinstance(value, str) or not _GCE_NAME.match(value):
        raise InvalidArgument(
            f"Invalid {kind} name {value!r}: must be 1-63 characters, start with a lowercase "
            "letter, and contain only lowercase letters, digits and hyphens."
        )
    return value


def validate_bigquery_id(kind: str, value: str) -> str:
    """Dataset and table ids: letters, digits and underscores only.

    These end up inside DuckDB DDL, so rejecting anything else here is the first line of
    defence against SQL injection (identifier quoting is the second).
    """
    if not isinstance(value, str) or not _BIGQUERY_ID.match(value):
        raise InvalidArgument(
            f"Invalid {kind} id {value!r}: only letters, numbers and underscores are allowed."
        )
    return value


def parse(name: str, *pattern: str) -> dict[str, str]:
    """Match ``projects/p/topics/t`` against ``("projects", "topics")`` -> ``{...}``.

    Returns a mapping keyed by the singular collection name (``project``, ``topic``).
    """
    parts = name.strip("/").split("/")
    if len(parts) != 2 * len(pattern):
        raise InvalidArgument(f"Invalid resource name {name!r}.")
    parsed: dict[str, str] = {}
    for index, collection in enumerate(pattern):
        if parts[2 * index] != collection:
            raise InvalidArgument(f"Invalid resource name {name!r}: expected {collection!r}.")
        parsed[collection.rstrip("s")] = parts[2 * index + 1]
    return parsed
