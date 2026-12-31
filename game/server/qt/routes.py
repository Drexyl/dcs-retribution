from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from game import Game
from game.commands.errors import InvalidCommandError
from game.intel.knowledge import can_target
from game.sim.simspeedsetting import SimSpeedSetting
from game.theater import MissionTarget, Player
from ..auth import ADMIN_VIEWER
from ..dependencies import GameContext, QtCallbacks, QtContext
from ..desktop import DesktopAction, ENDS_THE_TURN, WITHOUT_A_GAME
from ..lookups import (
    find_control_point,
    find_downed_pilot,
    find_flight,
    find_front_line,
    find_package,
    find_tgo,
)

router: APIRouter = APIRouter(prefix="/qt")


def require_targetable(game: Game, target: MissionTarget) -> None:
    side = ADMIN_VIEWER.intel_side
    if side is not None and not can_target(game.coalition_for(side), target):
        raise InvalidCommandError(
            "We don't know exactly where that is, so it can't be attacked yet."
        )


@router.post(
    "/create-package/front-line/{front_line_id}",
    operation_id="open_new_front_line_package_dialog",
    status_code=status.HTTP_200_OK,
)
def new_front_line_package(
    front_line_id: UUID,
    game: Game = Depends(GameContext.require),
    qt: QtCallbacks = Depends(QtContext.get),
) -> None:
    qt.create_new_package(find_front_line(game, front_line_id))


@router.post(
    "/create-package/tgo/{tgo_id}",
    operation_id="open_new_tgo_package_dialog",
    status_code=status.HTTP_200_OK,
)
def new_tgo_package(
    tgo_id: UUID,
    game: Game = Depends(GameContext.require),
    qt: QtCallbacks = Depends(QtContext.get),
) -> None:
    tgo = find_tgo(game, ADMIN_VIEWER, tgo_id)
    require_targetable(game, tgo)
    qt.create_new_package(tgo)


@router.post(
    "/info/tgo/{tgo_id}",
    operation_id="open_tgo_info_dialog",
    status_code=status.HTTP_200_OK,
)
def show_tgo_info(
    tgo_id: UUID,
    game: Game = Depends(GameContext.require),
    qt: QtCallbacks = Depends(QtContext.get),
) -> None:
    qt.show_tgo_info(find_tgo(game, ADMIN_VIEWER, tgo_id))


@router.post(
    "/create-package/control-point/{cp_id}",
    operation_id="open_new_control_point_package_dialog",
    status_code=status.HTTP_200_OK,
)
def new_cp_package(
    cp_id: UUID,
    game: Game = Depends(GameContext.require),
    qt: QtCallbacks = Depends(QtContext.get),
) -> None:
    cp = find_control_point(game, ADMIN_VIEWER, cp_id)
    require_targetable(game, cp)
    qt.create_new_package(cp)


@router.post(
    "/create-package/downed-pilot/{pilot_id}",
    operation_id="open_new_downed_pilot_package_dialog",
    status_code=status.HTTP_200_OK,
)
def new_downed_pilot_package(
    pilot_id: UUID,
    game: Game = Depends(GameContext.require),
    qt: QtCallbacks = Depends(QtContext.get),
) -> None:
    downed = find_downed_pilot(game, ADMIN_VIEWER, pilot_id)
    qt.create_new_package(downed)


@router.post(
    "/select-flight/{flight_id}",
    operation_id="select_flight",
    status_code=status.HTTP_200_OK,
)
def select_flight(
    flight_id: UUID,
    game: Game = Depends(GameContext.require),
    qt: QtCallbacks = Depends(QtContext.get),
) -> None:
    flight = find_flight(game, ADMIN_VIEWER, flight_id)
    qt.select_flight(flight)


@router.post(
    "/info/control-point/{cp_id}",
    operation_id="open_control_point_info_dialog",
    status_code=status.HTTP_200_OK,
)
def show_control_point_info(
    cp_id: UUID,
    game: Game = Depends(GameContext.require),
    qt: QtCallbacks = Depends(QtContext.get),
) -> None:
    cp = find_control_point(game, ADMIN_VIEWER, cp_id)
    qt.show_control_point_info(cp)


class DesktopStateJs(BaseModel):
    show_sim_speed: bool
    sim_speed: int
    #: The speeds on offer.
    sim_speeds: list[int]

    class Config:
        title = "DesktopState"


@router.get("/state", operation_id="get_desktop_state", response_model=DesktopStateJs)
def get_state(qt: QtCallbacks = Depends(QtContext.get)) -> DesktopStateJs:
    state = qt.state()
    return DesktopStateJs(
        show_sim_speed=state.show_sim_speed,
        sim_speed=state.sim_speed,
        sim_speeds=[s.speed_factor for s in SimSpeedSetting],
    )


@router.post(
    "/actions/{action}",
    operation_id="run_desktop_action",
    status_code=status.HTTP_200_OK,
)
def run_action(
    action: DesktopAction,
    turn: int | None = None,
    game: Game | None = Depends(GameContext.get),
    qt: QtCallbacks = Depends(QtContext.get),
) -> None:
    if game is None and action not in WITHOUT_A_GAME:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="No campaign is loaded.")
    if action in ENDS_THE_TURN and turn is None:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, detail="Say which turn to finish."
        )
    qt.run_action(action, turn)


@router.post(
    "/edit/package/{package_id}",
    operation_id="open_edit_package_dialog",
    status_code=status.HTTP_200_OK,
)
def edit_package(
    package_id: UUID,
    game: Game = Depends(GameContext.require),
    qt: QtCallbacks = Depends(QtContext.get),
) -> None:
    coalition, package = find_package(game, ADMIN_VIEWER, package_id)
    qt.edit_package(package, coalition.player)


@router.post(
    "/edit/flight/{flight_id}",
    operation_id="open_edit_flight_dialog",
    status_code=status.HTTP_200_OK,
)
def edit_flight(
    flight_id: UUID,
    game: Game = Depends(GameContext.require),
    qt: QtCallbacks = Depends(QtContext.get),
) -> None:
    qt.edit_flight(find_flight(game, ADMIN_VIEWER, flight_id))


class ShowAtoRequest(BaseModel):
    side: Player


@router.put("/ato", operation_id="show_ato", status_code=status.HTTP_200_OK)
def show_ato(body: ShowAtoRequest, qt: QtCallbacks = Depends(QtContext.get)) -> None:
    """Chooses the side that new packages are planned for."""
    if body.side is Player.NEUTRAL:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, detail="Neutral has no air tasking order."
        )
    qt.show_ato(body.side)


class SimSpeedRequest(BaseModel):
    speed: int


@router.put("/sim-speed", operation_id="set_sim_speed", status_code=status.HTTP_200_OK)
def set_sim_speed(
    body: SimSpeedRequest,
    game: Game = Depends(GameContext.require),
    qt: QtCallbacks = Depends(QtContext.get),
) -> None:
    try:
        speed = SimSpeedSetting.from_factor(body.speed)
    except ValueError:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, detail="That isn't one of the speeds."
        )
    if game.turn == 0:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, detail="Begin the campaign first."
        )
    qt.set_sim_speed(speed)
