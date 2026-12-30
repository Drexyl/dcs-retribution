from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from pydantic import BaseModel

from game.commands.revisions import REVISIONS
from game.server.units.routes import thumbnail_name
from game.theater import Player
from game.viewer import Viewer

if TYPE_CHECKING:
    from game import Game
    from game.ato import Flight, Package


class AtoFlightJs(BaseModel):
    id: UUID
    revision: str
    description: str
    departure: str
    #: Only when it lands somewhere else.
    arrival: str | None
    status: str
    #: False once it has started, when it can only be ordered home.
    cancelable: bool
    player_slots: int
    missing_pilots: int
    #: The name to ask for its picture by.
    thumbnail: str | None

    class Config:
        title = "AtoFlight"

    @staticmethod
    def for_flight(flight: Flight) -> AtoFlightJs:
        # Must be read before anything else. See RevisionTracker.of.
        revision = REVISIONS.of(flight.id)
        arrival = None
        if flight.arrival != flight.departure:
            arrival = flight.arrival.name
        return AtoFlightJs(
            id=flight.id,
            revision=revision,
            description=str(flight),
            departure=flight.departure.name,
            arrival=arrival,
            status=flight.state.description.title(),
            cancelable=flight.state.cancelable,
            player_slots=flight.client_count,
            missing_pilots=flight.missing_pilots,
            thumbnail=thumbnail_name(flight.unit_type),
        )


class AtoPackageJs(BaseModel):
    id: UUID
    revision: str
    #: What it does and where, with its own name if it was given one.
    description: str
    time_over_target: datetime
    flights: list[AtoFlightJs]

    class Config:
        title = "AtoPackage"

    @staticmethod
    def for_package(package: Package) -> AtoPackageJs:
        revision = REVISIONS.of(package.id)
        description = f"{package.package_description} {package.target.name}"
        if package.custom_name:
            description += f" ({package.custom_name})"
        return AtoPackageJs(
            id=package.id,
            revision=revision,
            description=description,
            time_over_target=package.time_over_target,
            flights=[AtoFlightJs.for_flight(f) for f in list(package.flights)],
        )


class AtoJs(BaseModel):
    side: Player
    packages: list[AtoPackageJs]

    class Config:
        title = "Ato"

    @staticmethod
    def all_in_game(game: Game, viewer: Viewer) -> list[AtoJs]:
        return [
            AtoJs(
                side=coalition.player,
                packages=[
                    AtoPackageJs.for_package(p) for p in list(coalition.ato.packages)
                ],
            )
            for coalition in (game.blue, game.red)
            if viewer.on_side(coalition.player)
        ]


class ClonedJs(BaseModel):
    package_id: UUID
    #: The flight to select. None for a package without any.
    flight_id: UUID | None

    class Config:
        title = "Cloned"
