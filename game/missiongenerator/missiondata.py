from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, TYPE_CHECKING
from uuid import uuid4

from dcs.flyingunit import FlyingUnit
from dcs.unitgroup import ShipGroup

from game.dcs.aircrafttype import AircraftType
from game.dcs.groundunittype import GroundUnitType
from game.missiongenerator.aircraft.alertjets import AlertJet
from game.missiongenerator.aircraft.flightdata import FlightData
from game.missiongenerator.movers import Mover
from game.missiongenerator.scriptedgroups import ScriptedGroup
from game.runways import RunwayData

if TYPE_CHECKING:
    from game.radio.radios import RadioFrequency
    from game.radio.tacan import TacanChannel
    from game.theater import ControlPoint
    from game.theater.player import Player
    from game.utils import Distance
    from uuid import UUID


@dataclass
class GroupInfo:
    group_name: str
    callsign: str
    freq: RadioFrequency
    blue: Player


@dataclass
class UnitInfo(GroupInfo):
    unit_name: str


@dataclass
class AwacsInfo(GroupInfo):
    """AWACS information for the kneeboard."""

    depature_location: Optional[str]
    start_time: datetime
    end_time: datetime
    unit: FlyingUnit  # reference to be used as L16 donor


@dataclass
class TankerInfo(GroupInfo):
    """Tanker information for the kneeboard."""

    variant: str
    tacan: Optional[TacanChannel]
    start_time: datetime
    end_time: datetime


@dataclass
class CarrierInfo(UnitInfo):
    """Carrier information."""

    tacan: TacanChannel
    icls_channel: int | None
    link4_freq: RadioFrequency | None
    ship_group: ShipGroup
    base: ControlPoint


@dataclass
class JtacInfo(UnitInfo):
    """JTAC information."""

    region: str
    code: str


@dataclass
class EscortInfo:
    """Escort leash information."""

    escort_group_id: int
    escorted_group_id: int
    engagement_range_meters: int


@dataclass
class CargoInfo:
    """Cargo information."""

    unit_type: str = field(default_factory=str)
    spawn_zone: str = field(default_factory=str)
    amount: int = field(default=1)


@dataclass
class LogisticsInfo:
    """Logistics information."""

    pilot_names: list[str]
    transport: AircraftType
    blue: Player

    group_name: str = field(default_factory=str)

    logistic_unit: str = field(default_factory=str)
    pickup_zone: str = field(default_factory=str)
    drop_off_zone: str = field(default_factory=str)
    target_zone: str = field(default_factory=str)
    cargo: list[CargoInfo] = field(default_factory=list)
    preload: bool = field(default=False)


@dataclass
class CtldTroopTemplate:
    """A late-activated troop group the CTLD plugin offers as troop cargo."""

    side: int
    name: str
    group_name: str
    troops: int


@dataclass
class CtldCrateTemplate:
    """A late-activated vehicle group the CTLD plugin builds from a crate."""

    side: int
    unit_type: str
    group_name: str


@dataclass
class FrontlineUnitGroupsInfo:
    group_name: str
    unit_type: GroundUnitType


@dataclass
class CsarPilotGroupInfo:
    """A downed pilot placed in the mission as a real ground group."""

    group_name: str
    #: The survivor's own unit. OpsCSAR.lua asks DCS's unit registry about this
    #: name to decide whether they are still in the world -- a group's cached unit
    #: handles can outlive the units themselves.
    unit_name: str
    group_id: int
    blue: bool


@dataclass
class MissionData:
    #: Comes back in the results, which tells them from those of any other mission.
    mission_id: str = field(default_factory=lambda: uuid4().hex)
    awacs: list[AwacsInfo] = field(default_factory=list)
    runways: list[RunwayData] = field(default_factory=list)
    carriers: list[CarrierInfo] = field(default_factory=list)
    flights: list[FlightData] = field(default_factory=list)
    packages: dict[int, list[FlightData]] = field(default_factory=dict)
    tankers: list[TankerInfo] = field(default_factory=list)
    jtacs: list[JtacInfo] = field(default_factory=list)
    logistics: list[LogisticsInfo] = field(default_factory=list)
    ctld_troop_templates: list[CtldTroopTemplate] = field(default_factory=list)
    ctld_crate_templates: list[CtldCrateTemplate] = field(default_factory=list)
    escorts: list[EscortInfo] = field(default_factory=list)
    cp_stack: dict[UUID, Distance] = field(default_factory=dict)
    player_frontline_groups: list[FrontlineUnitGroupsInfo] = field(default_factory=list)
    enemy_frontline_groups: list[FrontlineUnitGroupsInfo] = field(default_factory=list)
    #: Late-activated infantry template group names Ops.CSAR is constructed with,
    #: keyed by coalition ("blue"/"red"). Empty when CSAR is disabled.
    csar_pilot_templates: dict[str, str] = field(default_factory=dict)
    #: The actual downed-pilot groups placed in the mission, keyed by the
    #: DownedPilot's id (as a string). Used to wire the rescue helicopter's
    #: Embarking task to the right pilot, and to hand the group to Ops.CSAR.
    csar_pilot_groups: dict[str, CsarPilotGroupInfo] = field(default_factory=dict)
    #: Groups that aren't in the mission file, but are created by script.
    scripted_groups: list[ScriptedGroup] = field(default_factory=list)
    #: Parked fighters that the mission script may scramble.
    alert_jets: list[AlertJet] = field(default_factory=list)
    #: Front line groups that move, whose routes the mission script checks for water.
    moving_front_line_groups: list[str] = field(default_factory=list)
    #: The ATIS frequencies of the airfields that players use, by their names.
    atis: dict[str, RadioFrequency] = field(default_factory=dict)
    #: Groups that the mission script helps if they get stuck.
    movers: list[Mover] = field(default_factory=list)
