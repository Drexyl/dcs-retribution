"""Finds radio channels that are used for more than one thing."""

from __future__ import annotations

from collections.abc import Iterator
from typing import TYPE_CHECKING

from game.dcs.beacons import Beacons
from game.radio.ICLSContainer import ICLSContainer
from game.radio.Link4Container import Link4Container
from game.radio.RadioFrequencyContainer import RadioFrequencyContainer
from game.radio.TacanContainer import TacanContainer
from game.radio.radios import MHz, RadioFrequency
from game.radio.tacan import TacanChannel

if TYPE_CHECKING:
    from game import Game
    from game.coalition import Coalition

GUARD = (MHz(243), MHz(121, 500))


class CommsAllocations:
    """The channels that one side chose by hand, and those that the map uses."""

    def __init__(self, game: Game, coalition: Coalition) -> None:
        self.game = game
        self.coalition = coalition

    def _users(self) -> Iterator[object]:
        for package in self.coalition.ato.packages:
            yield package
            yield from package.flights
        for cp in self.game.theater.controlpoints:
            if cp.captured is self.coalition.player:
                yield cp

    def frequency_warning(
        self, user: object, frequency: RadioFrequency | None
    ) -> str | None:
        if frequency is None:
            return None
        if any(frequency.hertz == guard.hertz for guard in GUARD):
            return "This is a guard frequency. Check that you meant to use it."
        for other in self._users():
            taken = []
            if isinstance(other, RadioFrequencyContainer) and other is not user:
                taken.append(other.frequency)
            if isinstance(other, Link4Container) and other is not user:
                taken.append(other.link4)
            if frequency in taken:
                return "This frequency is used more than once."
        return None

    def tacan_in_use(self, user: object) -> set[TacanChannel]:
        """Channels used by anything else, including the map's own beacons."""
        used = {
            other.tacan
            for other in self._users()
            if other is not user and isinstance(other, TacanContainer)
        }
        for beacon in Beacons.iter_theater(self.game.theater):
            if beacon.occupies_tacan_channel:
                used.add(beacon.tacan_channel)
        return {channel for channel in used if channel is not None}

    def tacan_warning(self, user: object, channel: TacanChannel | None) -> str | None:
        if channel is not None and channel in self.tacan_in_use(user):
            return (
                "This TACAN channel is already used by a map beacon, another carrier "
                "or airfield, or a flight."
            )
        return None

    def icls_warning(self, user: object, channel: int | None) -> str | None:
        if channel is None:
            return None
        for other in self._users():
            if other is not user and isinstance(other, ICLSContainer):
                if other.icls_channel == channel:
                    return "This ICLS channel is used more than once."
        return None
