from __future__ import annotations

from types import SimpleNamespace
from typing import cast

from dcs import Mission
from dcs.action import DoScriptFile
from dcs.triggers import TriggerStart

from game import Game
from game.missiongenerator.luagenerator import LuaGenerator
from game.missiongenerator.missiondata import MissionData
from game.plugins import LuaPluginManager
from game.radio.radios import RadioRegistry
from game.settings import Settings


def _base_work_order_files() -> list[str]:
    base = next(
        p for p in LuaPluginManager.plugins() if p.definition.identifier == "base"
    )
    return [work_order.filename for work_order in base.definition.work_orders]


def test_water_relocate_registered_in_base_plugin() -> None:
    assert "water_relocate.lua" in _base_work_order_files()


def test_water_relocate_loaded_after_moose_and_utils() -> None:
    files = _base_work_order_files()
    assert files.index("water_relocate.lua") > files.index("Moose.lua")
    assert files.index("water_relocate.lua") > files.index("retribution_utils.lua")


def test_water_relocate_base_plugin_does_not_load_mist() -> None:
    assert not any("mist" in name.lower() for name in _base_work_order_files())


def test_water_relocate_injected_as_doscriptfile() -> None:
    mission = Mission()
    # inject_plugins only touches self.mission and self.plugin_scripts, so the
    # mission_data argument is unused here, and only the settings of the game are read.
    generator = LuaGenerator(
        cast(Game, SimpleNamespace(settings=Settings())),
        mission,
        cast(MissionData, None),
        RadioRegistry(),
    )

    generator.inject_plugins()

    assert "water_relocate" in generator.plugin_scripts
    load_triggers = [
        trigger
        for trigger in mission.triggerrules.triggers
        if isinstance(trigger, TriggerStart)
        and trigger.comment == "Load water_relocate"
    ]
    assert len(load_triggers) == 1
    assert any(isinstance(action, DoScriptFile) for action in load_triggers[0].actions)
