"""The paint schemes that a squadron can choose from."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from game.dcs.aircrafttype import AircraftType
    from game.factions import Faction
    from .squadron import Squadron


def available_liveries(squadron: Squadron) -> dict[str, str]:
    """Names by ID, in the order to show them."""
    return liveries_for(squadron.aircraft, squadron.coalition.faction)


def shown_livery(livery: str | None, liveries: dict[str, str]) -> str | None:
    """Presets don't always write a livery's ID the way it is listed."""
    if livery is not None and livery.lower() in liveries:
        return livery.lower()
    return livery


def liveries_for(aircraft: AircraftType, faction: Faction) -> dict[str, str]:
    """Names by ID, in the order to show them."""
    country = faction.country.shortname
    liveries = {
        livery
        for livery in aircraft.dcs_unit_type.iter_liveries()
        if livery.countries is None or country in livery.countries
        # Factions of more than one nation can use everything.
        or country in ("BLUE", "RED")
    }
    return {livery.id: livery.name for livery in sorted(liveries)}


def has_livery_overrides(squadron: Squadron) -> bool:
    """True if the faction names liveries for this aircraft that exist."""
    known = {ident.lower() for ident in available_liveries(squadron)}
    overrides = squadron.coalition.faction.liveries_overrides
    return any(name in known for name in overrides.get(squadron.aircraft, []))


def selected_livery(squadron: Squadron) -> str | None:
    """The livery that the squadron uses, if it is one of those available."""
    by_lower_case = {ident.lower(): ident for ident in available_liveries(squadron)}
    for wanted in (squadron.livery, squadron.aircraft.default_livery):
        if wanted and wanted.lower() in by_lower_case:
            return by_lower_case[wanted.lower()]
    return None
