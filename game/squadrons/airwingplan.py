"""Setting up a side's squadrons.

A plan describes the whole air wing as it should become. Nothing changes until it is
applied, so it can be put together at leisure, saved, and thrown away.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, TYPE_CHECKING
from uuid import UUID

import yaml
from dcs import Point

from game.ato import FlightType
from game.campaignloader.campaignairwingconfig import CampaignAirWingConfig
from game.dcs.aircrafttype import AircraftType
from game.theater import Airfield, ControlPoint
from .liveries import liveries_for, shown_livery
from .pilot import Pilot
from .squadron import Squadron
from .squadrondef import SquadronDef

if TYPE_CHECKING:
    from game.coalition import Coalition

MAX_SQUADRON_SIZE = 99


class AirWingPlanError(Exception):
    """A plan that can't be carried out, with a message fit to show the user."""


@dataclass(frozen=True)
class SquadronPlan:
    #: The squadron to change, or None to create one.
    id: UUID | None
    aircraft: AircraftType
    #: The name of the preset to create it from. None makes one up.
    preset: str | None
    name: str
    nickname: str | None
    #: None for the default.
    livery: str | None
    use_livery_set: bool
    max_size: int
    primary_task: FlightType
    auto_tasks: frozenset[FlightType]
    base: ControlPoint
    #: Names of the people who fly in it.
    players: tuple[str, ...]


def can_have_players(coalition: Coalition, aircraft: AircraftType) -> bool:
    return coalition.player.is_blue and aircraft.flyable


def can_be_based_at(aircraft: AircraftType, base: ControlPoint) -> bool:
    return base.can_operate(aircraft) or isinstance(base, Airfield)


def available_aircraft(coalition: Coalition) -> list[AircraftType]:
    """What the faction can use from the bases it has, by name."""
    bases = list(coalition.game.theater.control_points_for(coalition.player))
    return sorted(
        (
            aircraft
            for aircraft in coalition.faction.all_aircrafts
            if isinstance(aircraft, AircraftType)
            and any(base.can_operate(aircraft) for base in bases)
        ),
        key=lambda a: a.display_name,
    )


def plan_for(squadron: Squadron, preset: str | None = None) -> SquadronPlan:
    players = [p.name for p in squadron.pilot_pool if p.player]
    return SquadronPlan(
        id=squadron.id,
        aircraft=squadron.aircraft,
        preset=preset,
        name=squadron.name,
        nickname=squadron.nickname,
        livery=shown_livery(
            squadron.livery,
            liveries_for(squadron.aircraft, squadron.coalition.faction),
        ),
        use_livery_set=squadron.use_livery_set,
        max_size=squadron.max_size,
        primary_task=squadron.primary_task,
        auto_tasks=frozenset(squadron.auto_assignable_mission_types),
        base=squadron.location,
        players=(
            tuple(players)
            if can_have_players(squadron.coalition, squadron.aircraft)
            else ()
        ),
    )


def _preset(
    coalition: Coalition, plan: SquadronPlan, given_up: set[tuple[AircraftType, str]]
) -> SquadronDef:
    for preset in coalition.air_wing.squadron_defs.get(plan.aircraft, []):
        if preset.name == plan.preset:
            if preset.claimed and (plan.aircraft, preset.name) not in given_up:
                break
            return preset
    raise AirWingPlanError(f"The squadron {plan.preset} isn't available.")


def _known_liveries(coalition: Coalition, aircraft: AircraftType) -> set[str | None]:
    """Includes those that squadrons already use without the faction having them."""
    air_wing = coalition.air_wing
    known: set[str | None] = {*liveries_for(aircraft, coalition.faction)}
    known.update(s.livery for s in air_wing.squadrons.get(aircraft, []))
    known.update(d.livery for d in air_wing.squadron_defs.get(aircraft, []))
    return known


def _check(coalition: Coalition, plan: SquadronPlan) -> None:
    who = plan.name or str(plan.aircraft)
    if not plan.name.strip():
        raise AirWingPlanError("Every squadron needs a name.")
    if not 0 <= plan.max_size <= MAX_SQUADRON_SIZE:
        raise AirWingPlanError(f"{who} can have up to {MAX_SQUADRON_SIZE} aircraft.")
    if not plan.base.is_friendly(coalition.player):
        raise AirWingPlanError(f"{who} can't use {plan.base}.")
    if not can_be_based_at(plan.aircraft, plan.base):
        raise AirWingPlanError(f"The {plan.aircraft} can't use {plan.base}.")
    if not plan.aircraft.capable_of(plan.primary_task):
        raise AirWingPlanError(
            f"The {plan.aircraft} can't fly {plan.primary_task.value} missions."
        )
    if plan.livery is not None and plan.livery not in _known_liveries(
        coalition, plan.aircraft
    ):
        raise AirWingPlanError(f"{who} doesn't have that livery.")
    if plan.players and not can_have_players(coalition, plan.aircraft):
        raise AirWingPlanError(f"{who} can't have players.")


def apply_plans(coalition: Coalition, plans: Sequence[SquadronPlan]) -> None:
    """Makes the air wing match the plans, or raises before changing anything."""
    air_wing = coalition.air_wing
    existing = {s.id: s for s in air_wing.iter_squadrons()}
    kept = [p.id for p in plans if p.id is not None]
    if len(kept) != len(set(kept)):
        raise AirWingPlanError("The same squadron is in the plan twice.")
    removed = [s for s in existing.values() if s.id not in kept]
    given_up = {(s.aircraft, s.name) for s in removed}
    presets: dict[int, SquadronDef] = {}
    for index, plan in enumerate(plans):
        if plan.id is not None:
            if plan.id not in existing:
                raise AirWingPlanError(f"{plan.name} no longer exists.")
            if existing[plan.id].aircraft != plan.aircraft:
                raise AirWingPlanError("A squadron can't change its aircraft.")
        elif plan.aircraft not in coalition.faction.all_aircrafts:
            raise AirWingPlanError(f"Your faction doesn't have the {plan.aircraft}.")
        elif plan.preset is not None:
            presets[index] = _preset(coalition, plan, given_up)
        _check(coalition, plan)
    if len({id(p) for p in presets.values()}) != len(presets):
        raise AirWingPlanError("The same preset is used twice.")

    for squadron in removed:
        air_wing.unclaim_squadron_def(squadron)
    squadrons: dict[AircraftType, list[Squadron]] = defaultdict(list)
    for index, plan in enumerate(plans):
        if plan.id is not None:
            squadron = existing[plan.id]
        else:
            squadron_def = presets.get(
                index
            ) or air_wing.squadron_def_generator.generate_for_aircraft(plan.aircraft)
            squadron = Squadron.create_from(
                squadron_def,
                plan.primary_task,
                plan.max_size,
                plan.base,
                coalition,
                coalition.game,
            )
        _configure(squadron, plan)
        squadrons[plan.aircraft].append(squadron)
    air_wing.squadrons = squadrons


def _configure(squadron: Squadron, plan: SquadronPlan) -> None:
    squadron.name = plan.name.strip()
    squadron.nickname = plan.nickname or None
    squadron.livery = plan.livery
    squadron.use_livery_set = plan.use_livery_set and bool(squadron.livery_set)
    squadron.max_size = plan.max_size
    squadron.primary_task = plan.primary_task
    squadron.set_auto_assignable_mission_types(plan.auto_tasks)
    # Loading a save must not add what was left out here.
    squadron.csar_auto_assign_seeded = True
    squadron.recon_auto_assign_seeded = True
    squadron.newer_tasks_seeded = True
    squadron.assign_to_base(plan.base)
    if squadron.destination is plan.base:
        squadron.destination = None
    if can_have_players(squadron.coalition, squadron.aircraft):
        # First, so that they are the first to join.
        known = {p.name: p for p in squadron.pilot_pool if p.player}
        squadron.pilot_pool = [
            known.get(name) or Pilot(name, player=True) for name in plan.players
        ] + [p for p in squadron.pilot_pool if not p.player]


def to_config(coalition: Coalition, plans: Sequence[SquadronPlan]) -> dict[Any, Any]:
    """The plans in the format of the campaigns' own air wings."""
    presets = coalition.air_wing.squadron_defs
    config: dict[Any, Any] = defaultdict(list)
    for plan in plans:
        at = plan.base.at
        key = plan.base.full_name if isinstance(at, Point) else at.id
        is_preset = plan.name in {d.name for d in presets.get(plan.aircraft, [])}
        config[key].append(
            {
                "primary": plan.primary_task.value,
                "secondary": sorted(
                    t.value for t in plan.auto_tasks if t is not plan.primary_task
                ),
                "aircraft": [plan.name if is_preset else plan.aircraft.variant_id],
                "aircraft_type": plan.aircraft.display_name,
                "size": plan.max_size,
            }
        )
    return dict(config)


def save_config(
    coalition: Coalition, plans: Sequence[SquadronPlan], path: Path
) -> None:
    for plan in plans:
        _check(coalition, plan)
    with path.open("w", encoding="utf-8") as file:
        yaml.dump(to_config(coalition, plans), file)


def load_config(coalition: Coalition, path: Path) -> list[SquadronPlan]:
    """Works out what a saved air wing would be like for this side."""
    try:
        with path.open(encoding="utf-8") as file:
            data = yaml.safe_load(file)
        if not isinstance(data, dict):
            raise TypeError("not a mapping")
        config = CampaignAirWingConfig.from_campaign_data(data, coalition.game.theater)
    except (OSError, yaml.YAMLError, KeyError, TypeError, ValueError, AttributeError):
        raise AirWingPlanError("That isn't a saved air wing.")

    # Assigning squadrons changes the air wing and claims presets, so both are put
    # back afterwards.
    air_wing = coalition.air_wing
    before = air_wing.squadrons
    presets = [d for defs in air_wing.squadron_defs.values() for d in defs]
    claimed = [(d, d.claimed, d.name, d.nickname) for d in presets]
    try:
        air_wing.squadrons = defaultdict(list)
        for preset in presets:
            preset.claimed = False
        coalition.configure_default_air_wing(config)
        plans = []
        for squadron in air_wing.iter_squadrons():
            names = {d.name for d in air_wing.squadron_defs.get(squadron.aircraft, [])}
            preset_name = squadron.name if squadron.name in names else None
            plans.append(replace(plan_for(squadron, preset_name), id=None))
        return plans
    finally:
        air_wing.squadrons = before
        for preset, was_claimed, name, nickname in claimed:
            preset.claimed, preset.name, preset.nickname = was_claimed, name, nickname
