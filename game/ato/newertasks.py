"""Which aircraft and squadrons fly the mission types that DCS:Reckoning added.

Neither the files of the aircraft nor those of the campaigns know them, so both follow
from an older mission type that takes the same skills.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping

from .flighttype import FlightType

#: The first of these that an aircraft can do decides how good it is at the new one.
SIMILAR: Mapping[FlightType, tuple[FlightType, ...]] = {
    FlightType.BDA: (FlightType.RECON,),
    FlightType.ELINT: (FlightType.SEAD, FlightType.AEWC),
    FlightType.SURVEILLANCE: (FlightType.RECON, FlightType.ARMED_RECON),
    FlightType.KILLBOX: (FlightType.ARMED_RECON,),
    FlightType.SCUD_HUNT: (FlightType.ARMED_RECON,),
    FlightType.FAC_A: (FlightType.CAS,),
    FlightType.HVA_CAP: (FlightType.BARCAP, FlightType.TARCAP),
    FlightType.INTERCEPTION: (FlightType.BARCAP, FlightType.TARCAP),
    FlightType.CONVOY_ESCORT: (FlightType.CAS,),
    FlightType.MEDEVAC: (FlightType.CSAR,),
    FlightType.SPECIAL_FORCES: (FlightType.AIR_ASSAULT, FlightType.CSAR),
    FlightType.RUNWAY_REPAIR: (FlightType.TRANSPORT,),
}

#: What DCS must let an aircraft do to be given one of these. Any of them is enough. The
#: same as in AircraftBehavior, where taking off fails for other aircraft.
_ATTACKS = ("CAS", "AFAC", "Antiship Strike")
_WATCHES = ("Reconnaissance", "Ground Attack", "CAS", "AFAC", "Fighter Sweep")
_CARRIES = ("Transport",)
DCS_TASKS: Mapping[FlightType, tuple[str, ...]] = {
    FlightType.BDA: _WATCHES,
    FlightType.ELINT: (*_WATCHES, "AWACS"),
    FlightType.SURVEILLANCE: _WATCHES,
    FlightType.KILLBOX: _ATTACKS,
    FlightType.SCUD_HUNT: _ATTACKS,
    FlightType.FAC_A: _WATCHES,
    FlightType.HVA_CAP: ("CAP",),
    FlightType.INTERCEPTION: ("CAP",),
    FlightType.CONVOY_ESCORT: _ATTACKS,
    FlightType.MEDEVAC: (*_CARRIES, "Reconnaissance"),
    FlightType.SPECIAL_FORCES: (*_CARRIES, "Reconnaissance"),
    FlightType.RUNWAY_REPAIR: _CARRIES,
}

#: Not for bombers and large transports: these stay low and close to what they look for.
NIMBLE = frozenset(
    {FlightType.FAC_A, FlightType.SURVEILLANCE, FlightType.CONVOY_ESCORT}
)

#: Only for helicopters, because they land in the field.
FIELD_LANDINGS = frozenset({FlightType.MEDEVAC, FlightType.SPECIAL_FORCES})


def is_possible_in_dcs(task: FlightType, dcs_tasks: Collection[str]) -> bool:
    return any(name in dcs_tasks for name in DCS_TASKS[task])


def derived_priorities(
    known: Mapping[FlightType, int],
    is_helicopter: bool,
    dcs_tasks: Collection[str],
    is_large: bool = False,
) -> dict[FlightType, int]:
    """How good an aircraft is at the newer tasks that its file doesn't mention."""
    derived = {}
    for task, similar in SIMILAR.items():
        if task in known or (task in FIELD_LANDINGS and not is_helicopter):
            continue
        if not is_possible_in_dcs(task, dcs_tasks):
            continue
        if is_large and task in NIMBLE:
            continue
        value = next((known[s] for s in similar if s in known), None)
        if value is not None:
            derived[task] = value
    return derived


def newer_tasks_for(tasks: Collection[FlightType]) -> set[FlightType]:
    """What a squadron that is sent on these missions is also sent on."""
    return {
        task for task, similar in SIMILAR.items() if any(s in tasks for s in similar)
    }
