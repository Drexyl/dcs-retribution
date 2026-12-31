"""Runs a generated mission in a stand-in for the DCS scripting engine.

See dcs_world_mock.lua for what it can and can't show.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional
from zipfile import ZipFile

import pytest

lua51 = pytest.importorskip("lupa.lua51")

MOCK = Path(__file__).with_name("dcs_world_mock.lua")
MOOSE = Path("resources/plugins/base/Moose.lua")


class DcsWorld:
    def __init__(
        self,
        mission: Optional[Path] = None,
        saved_games: Path = Path("does_not_exist"),
        before_start: str = "",
    ) -> None:
        self.lua = lua51.LuaRuntime(unpack_returned_tuples=True)
        globals_ = self.lua.globals()
        self.files: dict[str, str] = {}
        if mission is not None:
            with ZipFile(mission) as miz:
                self.lua.execute(miz.read("mission").decode())
                self.lua.execute(miz.read("l10n/DEFAULT/dictionary").decode())
                self.lua.execute(miz.read("l10n/DEFAULT/mapResource").decode())
                for key, name in dict(globals_.mapResource.items()).items():
                    if name.endswith(".lua"):
                        text = miz.read(f"l10n/DEFAULT/{name}").decode()
                        self.files[key] = text
            globals_.DCS_MOCK_MISSION = globals_.mission
        folder = saved_games.as_posix() + "/"
        globals_.DCS_WORLD_FOLDER = folder
        self.lua.execute(MOCK.read_text(encoding="utf-8"))
        self.lua.execute("""
            lfs = {
                writedir = function() return DCS_WORLD_FOLDER end,
                currentdir = function() return DCS_WORLD_FOLDER end,
                attributes = function() end,
                mkdir = function() end,
                dir = function() return function() end end,
            }
            -- The tests must not write to the folders of the person who runs them.
            os.getenv = function(name)
                if name == "RETRIBUTION_EXPORT_DIR" then
                    return DCS_WORLD_FOLDER
                end
            end
            os.execute = function() error("The test tried to start a program") end
            """)
        # DCS takes these away from missions, and MOOSE asks whether they are there.
        self.lua.execute("require, package = nil, nil")
        self.lua.execute(before_start)
        if mission is not None:
            self._run_start_triggers()

    def _run_start_triggers(self) -> None:
        globals_ = self.lua.globals()
        globals_.a_do_script_file = self._run_file
        self.lua.execute("""
            local dictionary = dictionary or {}
            function getValueDictByKey(key) return dictionary[key] or key end
            function getValueResourceByKey(key) return key end
            function a_do_script(text) assert(loadstring(text))() end
            for i = 1, #mission.trig.actions do
                local start = mission.trig.funcStartup and mission.trig.funcStartup[i]
                if start then
                    assert(loadstring(mission.trig.actions[i]))()
                end
            end
            """)

    def _run_file(self, key: str) -> None:
        self.lua.execute(self.files[str(key)])

    def load_moose(self) -> None:
        self.lua.execute(MOOSE.read_text(encoding="utf-8"))

    def load_plugin(self, name: str) -> None:
        folder = Path("resources/plugins") / name
        plugin = json.loads((folder / "plugin.json").read_text(encoding="utf-8"))
        for order in plugin["scriptsWorkOrders"] + plugin["configurationWorkOrders"]:
            self.lua.execute((folder / order["file"]).read_text(encoding="utf-8"))

    def advance(self, seconds: float) -> None:
        self.lua.globals().mock.advance(seconds)

    def eval(self, expression: str) -> Any:
        return self.lua.eval(expression)

    def execute(self, code: str) -> Any:
        return self.lua.execute(code)

    @property
    def errors(self) -> list[str]:
        log = self.lua.globals().mock.log
        return [entry.text for entry in log.values() if entry.level == "error"]

    def lines_with(self, text: str) -> list[str]:
        log = self.lua.globals().mock.log
        return [entry.text for entry in log.values() if text in entry.text]
