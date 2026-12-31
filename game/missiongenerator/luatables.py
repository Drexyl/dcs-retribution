"""Python values as Lua source."""

from __future__ import annotations

from typing import Any

from dcs.lua.serialize import dumps


def lua_table(value: Any, name: str, indent: int | None = None) -> str:
    """Like the dumps of pydcs, but safe for keys that contain quotes.

    pydcs escapes texts, but not the keys of a table. Unit types have names such as
    M551 "Sheridan", and players choose the names of flights.
    """
    return str(dumps(_escape_keys(value), name, indent))


def _escape_keys(value: Any) -> Any:
    if isinstance(value, dict):
        return {_escape_key(k): _escape_keys(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_escape_keys(v) for v in value]
    return value


def _escape_key(key: Any) -> Any:
    if not isinstance(key, str):
        return key
    key = key.replace("\\", "\\\\").replace('"', '\\"')
    return key.replace("\n", "\\n").replace("\r", "\\r")
