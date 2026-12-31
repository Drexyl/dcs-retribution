"""Adds loadouts to the DCS mission editor's own files, where they can be reused."""

from __future__ import annotations

from pathlib import Path
from shutil import copyfile
from typing import Any

import dcs.lua as lua

from game.dcs.aircrafttype import AircraftType
from game.persistency import payloads_dir
from .loadouts import Loadout


def _to_dict(loadout: Loadout, name: str) -> dict[str, Any]:
    pylons = {}
    for index, (number, weapon) in enumerate(loadout.pylons.items(), 1):
        pylon: dict[str, Any] = {
            "CLSID": weapon.clsid if weapon else "<CLEAN>",
            "num": number,
        }
        if settings := loadout.pylon_settings.get(number):
            pylon["settings"] = settings
        pylons[index] = pylon
    return {"displayName": name, "name": name, "pylons": pylons, "tasks": {1: 31}}


def _payload_file(aircraft: AircraftType, backup: bool = False) -> Path:
    return payloads_dir(backup) / f"{aircraft.dcs_unit_type.id}.lua"


def back_up_payloads(aircraft: AircraftType) -> Path | None:
    """Copies the aircraft's file, returning where to, or None if it has none."""
    source = _payload_file(aircraft)
    if not source.exists():
        return None
    destination = _payload_file(aircraft, backup=True)
    copyfile(source, destination)
    return destination


def save_payload(aircraft: AircraftType, loadout: Loadout, name: str) -> Path:
    """Stores a loadout under a name, replacing any that already has it."""
    unit_type = aircraft.dcs_unit_type
    payload = _to_dict(loadout, name)
    path = _payload_file(aircraft)
    if path.exists():
        # The first change keeps the user's original.
        if not _payload_file(aircraft, backup=True).exists():
            back_up_payloads(aircraft)
        contents = lua.loads(path.read_text(encoding="utf-8"))["unitPayloads"]
        payloads = contents["payloads"]
        key = next(
            (k for k, p in payloads.items() if p["name"] == name),
            max(payloads, default=0) + 1,
        )
        payloads[key] = payload
    else:
        contents = {
            "name": unit_type.id,
            "payloads": {1: payload},
            "unitType": unit_type.id,
        }
    text = lua.dumps(contents, indent=1)
    path.write_text(
        f"local unitPayloads = {text}\nreturn unitPayloads", encoding="utf-8"
    )
    unit_type.add_to_payload_cache(path)
    unit_type.load_payloads()[name] = payload
    return path
