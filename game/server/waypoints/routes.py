from uuid import UUID

from fastapi import APIRouter, Depends, status
from starlette.responses import Response

from game import Game
from game.ato import Flight
from game.ato.flightwaypoint import FlightWaypoint
from game.ato.flightwaypointtype import FlightWaypointType
from game.commands.planning import MoveWaypoint
from game.server.auth import Viewer, current_viewer
from game.server.commands import CommandRunner, command_runner
from game.server.dependencies import GameContext
from game.server.leaflet import LeafletPoint
from game.server.lookups import find_flight
from game.server.waypoints.models import FlightWaypointJs
from game.utils import meters

router: APIRouter = APIRouter(prefix="/waypoints")


def waypoints_for_flight(flight: Flight) -> list[FlightWaypointJs]:
    departure = FlightWaypointJs.for_waypoint(
        FlightWaypoint(
            "TAKEOFF",
            FlightWaypointType.TAKEOFF,
            flight.departure.position,
            meters(0),
            "RADIO",
        ),
        flight,
        0,
    )
    return [departure] + [
        FlightWaypointJs.for_waypoint(w, flight, i)
        for i, w in enumerate(flight.flight_plan.waypoints, 1)
    ]


@router.get(
    "/{flight_id}",
    operation_id="list_all_waypoints_for_flight",
    response_model=list[FlightWaypointJs],
)
def all_waypoints_for_flight(
    flight_id: UUID,
    game: Game = Depends(GameContext.require),
    viewer: Viewer = Depends(current_viewer),
) -> list[FlightWaypointJs]:
    return waypoints_for_flight(find_flight(game, viewer, flight_id))


@router.post(
    "/{flight_id}/{waypoint_idx}/position",
    operation_id="set_waypoint_position",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def set_position(
    flight_id: UUID,
    waypoint_idx: int,
    position: LeafletPoint,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    commands.run(
        lambda game: MoveWaypoint(
            find_flight(game, viewer, flight_id),
            waypoint_idx,
            position.to_point(game.theater.terrain),
        )
    )
