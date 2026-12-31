"""Somewhere to look for a site that a side only suspects."""

from __future__ import annotations

from collections.abc import Iterator
from typing import TYPE_CHECKING

from game.theater.missiontarget import MissionTarget
from .knowledge import can_target, knowledge_of, site_of

if TYPE_CHECKING:
    from game.ato.flighttype import FlightType
    from game.coalition import Coalition
    from game.theater import Player, TheaterGroundObject


class SearchArea(MissionTarget):
    """The circle that a suspected site is in.

    Flight plans are drawn to the position of their target. Planning against this
    instead of the site keeps the site's real position out of them.
    """

    def __init__(self, coalition: Coalition, site: TheaterGroundObject) -> None:
        known = knowledge_of(coalition, site)
        if known is None:
            raise ValueError("Nothing is suspected there")
        super().__init__(f"{known.name} (search area)", known.position)
        #: In meters.
        self.radius = known.area_radius
        #: Must not be shown to whoever is searching.
        self.site = site

    def __eq__(self, other: object) -> bool:
        return (
            isinstance(other, SearchArea)
            and other.site is self.site
            and other.position == self.position
        )

    def __hash__(self) -> int:
        return hash(self.site.id)

    @property
    def distance_key(self) -> str:
        return f"{self.name} {self.position.x} {self.position.y}"

    def is_friendly(self, to_player: Player) -> bool:
        return self.site.is_friendly(to_player)

    @property
    def coalition(self) -> Coalition:
        return self.site.coalition

    def mission_types(self, for_player: Player) -> Iterator[FlightType]:
        from game.ato import FlightType

        if not self.is_friendly(for_player):
            yield FlightType.RECON
            yield FlightType.SCUD_HUNT
            yield from super().mission_types(for_player)


def target_as_known(coalition: Coalition, target: MissionTarget) -> MissionTarget:
    """What a side can fly to when it wants to go to something.

    That is the target itself if it knows where that is, or else the area to search.
    Raises a ValueError if the side doesn't know that there is anything.
    """
    if can_target(coalition, target):
        return target
    site = site_of(target)
    assert site is not None
    return SearchArea(coalition, site)
