"""What it means for a base to run short."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .depot import CRITICAL, SHORT, base_level

if TYPE_CHECKING:
    from game.theater import ControlPoint


def front_line_factor(cp: ControlPoint) -> float:
    """How many of its troops a base can keep at the front, from 0.4 to 1."""
    level = base_level(cp)
    if level is None or level.lowest >= SHORT:
        return 1.0
    return 0.4 + 0.6 * max(0.0, level.lowest) / SHORT


def repairs_continue(cp: ControlPoint) -> bool:
    """Runway repairs take twice as long at a base without fuel.

    They never stop completely: supplies may only be able to arrive by air.
    """
    level = base_level(cp)
    if level is None or level.fuel >= CRITICAL:
        return True
    return cp.coalition.game.turn % 2 == 0


def out_of_missiles(cp: ControlPoint) -> bool:
    level = base_level(cp)
    return level is not None and level.munitions < CRITICAL


def effects_on(cp: ControlPoint) -> list[str]:
    """Explains what a shortage means for a base."""
    level = base_level(cp)
    if level is None or level.lowest >= SHORT:
        return []
    effects = []
    if cp.has_active_frontline:
        share = front_line_factor(cp) * 100
        effects.append(f"Only {share:.0f}% of the usual troops can be at the front.")
    if level.fuel < SHORT:
        effects.append("Fuel limits how many aircraft can be sent.")
    if level.fuel < CRITICAL:
        effects.append("Runway repairs take twice as long.")
    if out_of_missiles(cp) and not cp.is_fleet:
        effects.append("The base's missile sites hold their fire.")
    return effects


def lose_stock(cp: ControlPoint) -> None:
    """Half of what a captured base had is burnt by those who leave."""
    if cp.base.stock is None:
        return
    cp.base.stock = cp.base.stock.scaled(0.5)
    # The new owner has other weapons and other aircraft.
    cp.base.stock.weapons = {}
    cp.base.stock_target = None
