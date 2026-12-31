"""Names for the reserves that live battlefield modules may use.

The mission script reports losses by these names, so they must stay the same between
generating a mission and processing its results.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from game.dcs.groundunittype import GroundUnitType
    from game.squadrons import Squadron
    from game.theater import ControlPoint


def aircraft_pool_id(squadron: Squadron) -> str:
    return f"aircraft/{squadron.id}"


def vehicle_pool_id(cp: ControlPoint, unit_type: GroundUnitType) -> str:
    return f"vehicle/{cp.id}/{unit_type.variant_id}"
