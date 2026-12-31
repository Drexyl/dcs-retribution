from __future__ import annotations

from typing import TYPE_CHECKING, Optional
from uuid import UUID

from pydantic import BaseModel

from game.dcs.groundunittype import GroundUnitType
from game.ground_forces.ai_ground_planner import reserve_armor_for
from game.missiongenerator.motorpoolpopulator import (
    motorpools_at,
    select_capped,
)
from game.commands.revisions import REVISIONS
from game.intel.knowledge import Knowledge, knowledge_of, sees_everything
from game.viewer import Permission, Viewer
from game.server.leaflet import LeafletPoint
from game.theater.theatergroundobject import MotorpoolGroundObject, ShipGroundObject

if TYPE_CHECKING:
    from game import Game
    from game.theater import TheaterGroundObject


def sees_site(tgo: TheaterGroundObject, viewer: Viewer) -> bool:
    """True if the viewer can look at a site, rather than rely on intelligence."""
    cp = tgo.control_point
    return sees_everything(cp.coalition.game, viewer.intel_side, cp.captured)


class AggregateGroundUnitEntry(BaseModel):
    unit_type: str
    display_name: str
    count: int


class IntelJs(BaseModel):
    """How good an enemy site's description is."""

    #: From 1 (suspected) to 4 (assessed).
    level: int
    label: str
    source: str
    age_turns: int
    #: The site is somewhere this close to the position, in meters. 0 if it is exact.
    area_radius: float

    class Config:
        title = "Intel"


class TgoJs(BaseModel):
    id: UUID
    name: str
    control_point_name: str
    category: str
    blue: bool
    position: LeafletPoint
    units: list[str]  # TODO: Event stream
    reserve_units: list[str]
    expected_inventory: Optional[list[AggregateGroundUnitEntry]]
    unrendered_reserve: Optional[list[AggregateGroundUnitEntry]]
    in_transit_units: Optional[list[AggregateGroundUnitEntry]]
    inbound_units: Optional[list[AggregateGroundUnitEntry]]
    threat_ranges: list[float]  # TODO: Event stream
    detection_ranges: list[float]  # TODO: Event stream
    dead: bool  # TODO: Event stream
    sidc: str  # TODO: Event stream
    task: Optional[tuple[str, str]]
    mobile: bool
    destination: Optional[LeafletPoint]
    revision: str
    #: Null if the viewer simply sees the site.
    intel: Optional[IntelJs]

    class Config:
        title = "Tgo"

    @staticmethod
    def _aggregate_entries(
        counts: dict[GroundUnitType, int],
    ) -> list[AggregateGroundUnitEntry]:
        return [
            AggregateGroundUnitEntry(
                unit_type=unit_type.variant_id,
                display_name=unit_type.display_name,
                count=count,
            )
            for unit_type, count in sorted(
                counts.items(), key=lambda item: item[0].variant_id
            )
            if count > 0
        ]

    @staticmethod
    def for_viewer(tgo: TheaterGroundObject, viewer: Viewer) -> TgoJs | None:
        """Describes a site as the viewer knows it, or None if they don't know it."""
        if sees_site(tgo, viewer):
            return TgoJs._for_tgo(tgo, viewer)
        assert viewer.intel_side is not None
        coalition = tgo.control_point.coalition.game.coalition_for(viewer.intel_side)
        known = knowledge_of(coalition, tgo)
        return None if known is None else TgoJs._for_knowledge(known)

    @staticmethod
    def _for_knowledge(known: Knowledge) -> TgoJs:
        tgo = known.tgo
        return TgoJs(
            id=tgo.id,
            name=known.name,
            control_point_name=known.base_name,
            category=known.category,
            blue=tgo.control_point.captured.is_blue,
            position=known.position.latlng(),
            units=[u.name + ("" if u.alive else " [DEAD]") for u in known.units],
            reserve_units=[],
            expected_inventory=None,
            unrendered_reserve=None,
            in_transit_units=None,
            inbound_units=None,
            threat_ranges=list(known.threat_ranges),
            detection_ranges=list(known.detection_ranges),
            dead=known.is_destroyed,
            sidc=str(known.sidc),
            task=(
                (tgo.task.description, tgo.task.role.value)
                if tgo.task is not None and known.is_identified
                else None
            ),
            mobile=False,
            destination=None,
            revision="",
            intel=IntelJs(
                level=known.level,
                label=known.level.label,
                source=known.report.source.value,
                age_turns=known.age,
                area_radius=known.area_radius,
            ),
        )

    @staticmethod
    def _for_tgo(tgo: TheaterGroundObject, viewer: Viewer) -> TgoJs:
        # Must be read before anything else. See RevisionTracker.of.
        owner = tgo.control_point.captured
        owned = viewer.on_side(owner)
        # Even the fact that something changed is the owner's business.
        revision = REVISIONS.of(tgo.id) if owned else ""
        # What is parked in a motorpool is that side's reserve, so all of it is hidden.
        hidden = isinstance(tgo, MotorpoolGroundObject) and not owned
        groups = [] if hidden else tgo.groups
        threat_ranges = [group.max_threat_range().meters for group in groups]
        detection_ranges = [group.max_detection_range().meters for group in groups]
        if tgo.control_point.captured.is_blue:
            blue = True
        else:
            blue = False
        mobile = isinstance(tgo, ShipGroundObject) and viewer.may(
            Permission.COMMAND_SIDE, owner
        )
        destination: Optional[LeafletPoint] = None
        if (
            isinstance(tgo, ShipGroundObject)
            and owned
            and tgo.target_position is not None
        ):
            destination = LeafletPoint.from_latlng(tgo.target_position.latlng())
        reserve_units: list[str] = []
        expected_inventory: Optional[list[AggregateGroundUnitEntry]] = None
        unrendered_reserve: Optional[list[AggregateGroundUnitEntry]] = None
        in_transit_units: Optional[list[AggregateGroundUnitEntry]] = None
        inbound_units: Optional[list[AggregateGroundUnitEntry]] = None
        if owned and isinstance(tgo, MotorpoolGroundObject):
            reserve_units = [unit.display_name for unit in tgo.units]
            motorpools = motorpools_at(tgo.control_point)
            if motorpools and motorpools[0] is tgo:
                control_point = tgo.control_point
                # The setting hides enemy stock from the admin, who is also a player.
                # A side's own account always sees its own.
                if (
                    not viewer.is_admin
                    or control_point.detailed_ground_inventory_visible
                ):
                    reserve = reserve_armor_for(control_point)
                    settings = control_point.coalition.game.settings
                    selected = (
                        select_capped(reserve, settings.motorpool_spawn_cap)
                        if settings.motorpool_enabled
                        else {}
                    )
                    unrendered_reserve = TgoJs._aggregate_entries(
                        {
                            unit_type: count - selected.get(unit_type, 0)
                            for unit_type, count in reserve.items()
                        }
                    )
                    buckets = control_point.ground_inventory_buckets()
                    expected_inventory = TgoJs._aggregate_entries(
                        buckets.expected_inventory
                    )
                    inbound_units = TgoJs._aggregate_entries(buckets.inbound_units)
                    in_transit_units = TgoJs._aggregate_entries(
                        buckets.in_transit_units
                    )
        return TgoJs(
            id=tgo.id,
            name=tgo.name,
            control_point_name=tgo.control_point.name,
            category=tgo.category,
            blue=blue,
            position=tgo.position.latlng(),
            units=[] if hidden else [unit.display_name for unit in tgo.units],
            reserve_units=reserve_units,
            expected_inventory=expected_inventory,
            unrendered_reserve=unrendered_reserve,
            in_transit_units=in_transit_units,
            inbound_units=inbound_units,
            threat_ranges=threat_ranges,
            detection_ranges=detection_ranges,
            dead=tgo.is_dead and not hidden,
            sidc=str(tgo.sidc()),
            task=(
                (
                    groups[0].ground_object.task.description,
                    groups[0].ground_object.task.role.value,
                )
                if groups and groups[0].ground_object.task is not None
                else None
            ),
            mobile=mobile,
            destination=destination,
            revision=revision,
            intel=None,
        )

    @staticmethod
    def all_in_game(game: Game, viewer: Viewer) -> list[TgoJs]:
        tgos = []
        for control_point in game.theater.controlpoints:
            for tgo in control_point.connected_objectives:
                if tgo.is_control_point:
                    continue
                if (seen := TgoJs.for_viewer(tgo, viewer)) is not None:
                    tgos.append(seen)
        return tgos
