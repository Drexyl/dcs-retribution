"""Editing a faction mid-campaign has to rebuild the coalition's forces.

`ArmedForces` is built from the faction once, in `Coalition.__init__`, and every
`ForceGroup` freezes the unit list it could reach at that moment. So a faction edit that
does not trigger a rebuild is invisible to every buy menu until the next campaign.
"""

from __future__ import annotations

from typing import Any

import pytest

from game import persistency

from game.armedforces.armedforces import ArmedForces
from game.data.units import UnitClass
from game.dcs.groundunittype import GroundUnitType
from game.factions import FACTIONS


@pytest.fixture(autouse=True)
def _init_persistency(tmp_path_factory: pytest.TempPathFactory) -> None:
    # Layout/preset loading reads the DCS saved-game folder, only configured once the
    # app boots. An empty temp dir makes it fall back to the bundled resources.
    persistency.setup(
        str(tmp_path_factory.mktemp("saved_games")),
        prefer_liberation_payloads=False,
        port=0,
    )


def _ewr_options(faction: Any) -> set[str]:
    """What the generic Early-Warning Radar site would offer for this faction."""
    forces = ArmedForces(faction)
    offered: set[str] = set()
    for force_group in forces.forces:
        for layout in force_group.layouts:
            if layout.name != "Early-Warning Radar":
                continue
            for unit_group in layout.all_unit_groups:
                for unit_type in force_group.unit_types_for_group(unit_group):
                    offered.add(unit_type.display_name)
    return offered


def test_an_added_early_warning_radar_reaches_the_buy_menu() -> None:
    """The reported case: adding an EWR to a faction left the EWR site still offering
    the SAM search radars it had fallen back to."""
    faction = FACTIONS["Bluefor Modern"]
    before = _ewr_options(faction)
    assert before, "the EWR site should offer something"

    added = GroundUnitType.named("EWR 1L13")
    assert added.unit_class is UnitClass.EARLY_WARNING_RADAR
    if added in faction.air_defense_units:
        return  # already fielded; nothing this test can add

    faction.air_defense_units.add(added)
    faction.__dict__.pop("accessible_units", None)
    try:
        after = _ewr_options(faction)
        assert added.display_name in after, (
            "a rebuild must pick up the unit the faction gained; without one the buy "
            "menu keeps whatever the ForceGroup froze at campaign start"
        )
    finally:
        faction.air_defense_units.discard(added)
        faction.__dict__.pop("accessible_units", None)
