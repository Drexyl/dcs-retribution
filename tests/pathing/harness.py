"""Runs the real Moose.lua and astarpathing plugin against a simulated DCS."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from lupa.lua51 import LuaRuntime  # type: ignore[import-untyped]

REPO = Path(__file__).parents[2]
PLUGINS = REPO / "resources" / "plugins"
PLUGIN_DIR = PLUGINS / "astarpathing"
MOCK_FILE = Path(__file__).parent / "dcs_mock.lua"

LIBRARY_FILES = [
    "astar_core.lua",
    "astar_terrain.lua",
    "astar_ground.lua",
    "astar_naval.lua",
    "astar_carrier.lua",
]
MAIN_FILE = "astar_main.lua"


@lru_cache(maxsize=None)
def _source(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def run_file(lua: Any, path: Path) -> None:
    lua.globals().HARNESS_SRC = _source(path)
    lua.globals().HARNESS_NAME = f"@{path.name}"
    error = lua.execute("""
        local f, e = loadstring(HARNESS_SRC, HARNESS_NAME)
        if not f then return e end
        local ok, err = xpcall(f, debug.traceback)
        if not ok then return tostring(err) end
        return nil
        """)
    if error:
        raise RuntimeError(f"{path.name}: {error}")


def make_lua(
    *, moose: bool = True, data: str = "{}", options: str = "{}", load: bool = True
) -> Any:
    """Build a Lua runtime with the plugin library loaded.

    `data` and `options` are Lua table literals for dcsRetribution.Pathing and the
    plugin options. `astar_main.lua` is not run; call `start(lua)` for that.
    """
    lua = LuaRuntime(unpack_returned_tuples=True)
    run_file(lua, MOCK_FILE)
    if moose:
        run_file(lua, PLUGINS / "base" / "Moose.lua")
        # Moose schedules its own housekeeping against DCS objects we do not model.
        lua.execute("MOCK.timers = {}; MOCK.errors = {}")
    lua.execute(
        f"dcsRetribution = {{ Pathing = {data},"
        f" plugins = {{ astarpathing = {options} }} }}"
    )
    if load:
        for name in LIBRARY_FILES:
            if (PLUGIN_DIR / name).exists():
                run_file(lua, PLUGIN_DIR / name)
    return lua


def start(lua: Any) -> None:
    run_file(lua, PLUGIN_DIR / MAIN_FILE)


def errors(lua: Any) -> list[str]:
    return list(lua.eval("MOCK.errors").values())


def log(lua: Any) -> list[str]:
    return [str(line) for line in lua.eval("MOCK.log").values()]
