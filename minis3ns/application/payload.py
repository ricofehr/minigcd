"""Typed reads of client JSON.

Request bodies arrive as whatever the caller sent. Reaching into them directly turns a
wrong-typed field into an ``AttributeError`` or ``TypeError``, which the gateway can only
render as a bare 500 — the client learns nothing and the emulator looks broken. Every read
of a client-supplied field goes through here so a bad type becomes ``INVALID_ARGUMENT``.
"""

from __future__ import annotations

from typing import Any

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
