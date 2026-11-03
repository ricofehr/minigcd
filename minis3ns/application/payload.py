"""Typed reads of client JSON.

Request bodies arrive as whatever the caller sent. Reaching into them directly turns a
wrong-typed field into an ``AttributeError`` or ``TypeError``, which the gateway can only
render as a bare 500 — the client learns nothing and the emulator looks broken. Every read
of a client-supplied field goes through here so a bad type becomes ``INVALID_ARGUMENT``.
"""

from __future__ import annotations

import copy
from typing import Any, Iterable

from ..domain.errors import InvalidArgument


def as_str(payload: Any, field: str, default: str = "") -> str:
    value = _get(payload, field)
    if value is None:
        return default
    if isinstance(value, str):
        return value
    raise InvalidArgument(f"Field {field!r} must be a string, got {_kind(value)}.")


def as_int(payload: Any, field: str, default: int = 0) -> int:
    value = _get(payload, field)
    if value is None:
        return default
    if isinstance(value, bool):
        raise InvalidArgument(f"Field {field!r} must be an integer, got a boolean.")
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        return int(value)
    raise InvalidArgument(f"Field {field!r} must be an integer, got {_kind(value)}.")


def as_float(payload: Any, field: str, default: float = 0.0) -> float:
    """Proto3 JSON lets a double arrive as a number or as a quoted string; both are valid."""
    value = _get(payload, field)
    if value is None:
        return default
    if isinstance(value, bool):
        raise InvalidArgument(f"Field {field!r} must be a number, got a boolean.")
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            pass
    raise InvalidArgument(f"Field {field!r} must be a number, got {_kind(value)}.")


def as_bool(payload: Any, field: str, default: bool = False) -> bool:
    value = _get(payload, field)
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    raise InvalidArgument(f"Field {field!r} must be a boolean, got {_kind(value)}.")


def as_dict(payload: Any, field: str, default: dict | None = None) -> dict:
    value = _get(payload, field)
    if value is None:
        return dict(default or {})
    if isinstance(value, dict):
        return value
    raise InvalidArgument(f"Field {field!r} must be an object, got {_kind(value)}.")


def as_list(payload: Any, field: str, default: list | None = None) -> list:
    value = _get(payload, field)
    if value is None:
        return list(default or [])
    if isinstance(value, list):
        return value
    raise InvalidArgument(f"Field {field!r} must be an array, got {_kind(value)}.")


def as_enum(payload: Any, field: str, by_number: dict[int, str], default: str = "") -> str:
    """Read a proto3 enum, which arrives as either its name or its number.

    The generated REST clients request ``$alt=json;enum-encoding=int``, so an enum reaches the
    emulator as ``1`` rather than ``"ENCRYPT_DECRYPT"``. Proto3 JSON permits both encodings, so
    the emulator has to accept both — this is the single most common conformance failure, and
    it is invisible to a handwritten-HTTP test because those always send the name.

    An unknown number is passed through as its digits rather than rejected: the emulator does
    not need to know every value of an enum it merely echoes.
    """
    value = _get(payload, field)
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        raise InvalidArgument(f"Field {field!r} must be an enum name or number, got a boolean.")
    if isinstance(value, int):
        return by_number.get(value, str(value))
    if isinstance(value, str):
        return value
    raise InvalidArgument(f"Field {field!r} must be an enum name or number, got {_kind(value)}.")


def as_dict_list(payload: Any, field: str) -> list[dict]:
    """An array of objects — the shape of ``disks``, ``networkInterfaces`` and friends."""
    entries = as_list(payload, field)
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            raise InvalidArgument(
                f"Field {field!r}[{index}] must be an object, got {_kind(entry)}."
            )
    return entries


def require_dict(value: Any, field: str) -> dict:
    if isinstance(value, dict):
        return value
    raise InvalidArgument(f"Field {field!r} must be an object, got {_kind(value)}.")


def _get(payload: Any, field: str) -> Any:
    """Read a field, treating an explicit JSON ``null`` as absent, as proto3 JSON does."""
    if not isinstance(payload, dict):
        raise InvalidArgument(f"Expected an object to read {field!r} from, got {_kind(payload)}.")
    return payload.get(field)


def _kind(value: Any) -> str:
    return {
        dict: "an object",
        list: "an array",
        str: "a string",
        bool: "a boolean",
        int: "a number",
        float: "a number",
        type(None): "null",
    }.get(type(value), type(value).__name__)


MAP_FIELDS = frozenset(
    {
        "labels",
        "annotations",
        "dimensions",
        "pypiPackages",
        "envVariables",
        "airflowConfigOverrides",
    }
)
"""Fields whose keys are user data. A mask path below one names a key, never a field, so it
is not camel-cased: ``labels.my_label`` is the label ``my_label``."""


def apply_update_mask(
    resource: dict[str, Any],
    payload: dict[str, Any],
    update_mask: str,
    protected: Iterable[str] = (),
) -> dict[str, Any]:
    """Patch ``resource`` with ``payload`` the way a Google ``PATCH ?updateMask=`` does.

    Each mask path is followed field by field, so ``config.softwareConfig.imageVersion``
    replaces that one value and leaves the rest of ``config`` alone; a path the body does not
    carry clears that leaf only. Segments may be snake_case, as clients often send them.
    Without a mask, every top-level field in the body replaces its namesake. ``protected``
    top-level fields — the output-only and immutable ones — are never touched, whatever the
    mask says.
    """
    paths = [path.strip() for path in update_mask.split(",") if path.strip()]
    patched = copy.deepcopy(resource)
    for path in paths or list(payload):
        segments = _field_path(path)
        if segments[0] in protected:
            continue
        value = _lookup(payload, segments)
        if value is None:
            _remove(patched, segments)
        else:
            _assign(patched, segments, copy.deepcopy(value))
    return patched


def _field_path(path: str) -> list[str]:
    segments: list[str] = []
    in_map = False
    for segment in path.split("."):
        segments.append(segment if in_map else _camel(segment))
        in_map = in_map or segments[-1] in MAP_FIELDS
    return segments


def _lookup(source: Any, segments: list[str]) -> Any:
    for segment in segments:
        if not isinstance(source, dict):
            return None
        source = source.get(segment)
    return source


def _assign(target: dict[str, Any], segments: list[str], value: Any) -> None:
    for segment in segments[:-1]:
        if not isinstance(target.get(segment), dict):
            target[segment] = {}
        target = target[segment]
    target[segments[-1]] = value


def _remove(target: Any, segments: list[str]) -> None:
    for segment in segments[:-1]:
        target = target.get(segment) if isinstance(target, dict) else None
    if isinstance(target, dict):
        target.pop(segments[-1], None)


def _camel(name: str) -> str:
    head, *rest = name.split("_")
    return head + "".join(part.capitalize() for part in rest)
