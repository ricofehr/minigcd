"""Resource-name parsing and validation, plus the deterministic synthesis helpers.

GCP resource names are structured strings (``projects/p/topics/t``) and most API errors in
practice come from getting them wrong, so the parsing lives in the domain.

:func:`numeric_id` and :func:`synthetic_address` sit here for a related reason: the emulator
has to invent ids and addresses, and inventing them *randomly* makes a persisted emulator
report a different value after every restart, which reads as drift. Both are pure functions
of a seed.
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
_FEDERATION_ID = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?$")
_TOKEN_ID = re.compile(r"^[A-Za-z0-9_-]{1,255}$")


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


def validate_token_id(kind: str, value: str) -> str:
    """Ids such as a secret's: letters, digits, ``-`` and ``_``, up to 255 characters.

    Never a ``/``: the id becomes the last segment of a resource name, and one that carried a
    slash would nest under — and be listed as part of — another resource.
    """
    if not isinstance(value, str) or not _TOKEN_ID.match(value):
        raise InvalidArgument(
            f"Invalid {kind} id {value!r}: must be 1-255 letters, digits, hyphens or "
            "underscores."
        )
    return value


FEDERATION_RESERVED_PREFIX = "gcp-"
"""Reserved by Google on every federation id, so a pool called ``gcp-corp`` is refused."""


def validate_federation_id(kind: str, value: str, minimum: int, maximum: int) -> str:
    """Pool and provider ids, which are stricter than the general resource-name rule.

    Worth its own validator rather than reusing :func:`validate_gce_name`: a four-character
    workforce pool id is legal as a GCE name and rejected by the real API, and finding that out
    at ``terraform apply`` against S3NS is exactly what this emulator exists to prevent.
    """
    if not isinstance(value, str) or not _FEDERATION_ID.match(value):
        raise InvalidArgument(
            f"Invalid {kind} id {value!r}: only lowercase letters, digits and hyphens are "
            "allowed, and it cannot start or end with a hyphen."
        )
    if not minimum <= len(value) <= maximum:
        raise InvalidArgument(
            f"Invalid {kind} id {value!r}: must be {minimum}-{maximum} characters, got "
            f"{len(value)}."
        )
    if value.startswith(FEDERATION_RESERVED_PREFIX):
        raise InvalidArgument(
            f"Invalid {kind} id {value!r}: the {FEDERATION_RESERVED_PREFIX!r} prefix is reserved."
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


def numeric_id(seed: str) -> str:
    """Stable synthetic resource id, so repeated runs produce the same value.

    Deterministic on purpose: ``hash()`` is salted per process, so an id built from it would
    change on every restart and show up as drift in a persisted emulator.
    """
    total = sum(ord(character) * (index + 1) for index, character in enumerate(seed))
    return str(1000000000000000000 + total * 7919 % 899999999999999999)


def synthetic_address(prefix: str, seed: str) -> str:
    """A stable IPv4 address in ``prefix``, e.g. ``synthetic_address("35.190", key)``.

    ``prefix`` supplies the first two octets; the last two are derived from the seed.
    """
    digest = int(numeric_id(seed))
    return f"{prefix}.{digest % 254 + 1}.{digest // 254 % 254 + 1}"


def short_name(value: str) -> str:
    """GCP accepts a bare name and a full resource URL interchangeably; keep the last segment."""
    return value.rstrip("/").rsplit("/", 1)[-1] if value else ""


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
