"""The window of a base: what is there, purchases, transfers and front lines."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel
from starlette.responses import Response

from game import Game
from game.commands.cheats import CaptureBase, MoveFrontLine, ToggleRunwayDamage
from game.commands.economy import (
    BaseCommsChanges,
    EditBaseComms,
    RepairRunway,
    TradeAircraft,
    TradeGroundUnits,
)
from game.commands.errors import InvalidCommandError
from game.commands.frontline import SetFrontLineStance
from game.commands.transfers import OrderTransfer, SendSupplies
from game.dcs.groundunittype import GroundUnitType
from game.logistics.stock import Stock
from game.theater import CombatStance
from ..auth import Viewer, current_viewer
from ..commands import CommandRunner, command_runner
from ..dependencies import GameContext
from ..lookups import find_control_point, find_squadron
from ..planning.comms import FrequencyJs, TacanJs
from ..planning.routes import changes_in
from .models import BaseWindowJs, IclsJs

router: APIRouter = APIRouter(prefix="/bases")


@router.get("/{cp_id}", operation_id="get_base", response_model=BaseWindowJs)
def get_base(
    cp_id: UUID,
    game: Game = Depends(GameContext.require),
    viewer: Viewer = Depends(current_viewer),
) -> BaseWindowJs:
    return BaseWindowJs.for_viewer(find_control_point(game, viewer, cp_id), viewer)


class TradeRequest(BaseModel):
    #: Negative to sell.
    quantity: int


@router.post(
    "/{cp_id}/squadrons/{squadron_id}/trade",
    operation_id="trade_aircraft",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def trade_aircraft(
    cp_id: UUID,
    squadron_id: UUID,
    body: TradeRequest,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    """The revision is the base's."""

    def build(game: Game) -> TradeAircraft:
        squadron = find_squadron(game, viewer, squadron_id)
        if squadron.location is not find_control_point(game, viewer, cp_id):
            raise InvalidCommandError("That squadron has moved to another base.")
        return TradeAircraft(squadron, body.quantity)

    commands.run(build)


class GroundUnitTradeRequest(TradeRequest):
    unit_type: str


@router.post(
    "/{cp_id}/ground-units/trade",
    operation_id="trade_ground_units",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def trade_ground_units(
    cp_id: UUID,
    body: GroundUnitTradeRequest,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    try:
        unit_type = GroundUnitType.named(body.unit_type)
    except KeyError:
        raise InvalidCommandError("There is no such unit.")
    commands.run(
        lambda game: TradeGroundUnits(
            find_control_point(game, viewer, cp_id), unit_type, body.quantity
        )
    )


@router.post(
    "/{cp_id}/repair-runway",
    operation_id="repair_runway",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def repair_runway(
    cp_id: UUID,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    commands.run(lambda game: RepairRunway(find_control_point(game, viewer, cp_id)))


class BaseCommsRequest(BaseModel):
    """Only the fields that are sent are changed. Null is for automatic."""

    frequency: FrequencyJs | None = None
    link4: FrequencyJs | None = None
    tacan: TacanJs | None = None
    icls: IclsJs | None = None


@router.patch(
    "/{cp_id}/comms",
    operation_id="edit_base_comms",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def edit_comms(
    cp_id: UUID,
    body: BaseCommsRequest,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    changes = changes_in(
        body,
        frequency=body.frequency and (body.frequency.mhz, body.frequency.modulation),
        link4=body.link4 and (body.link4.mhz, body.link4.modulation),
        tacan=body.tacan and (body.tacan.channel, body.tacan.band, body.tacan.name),
        icls=body.icls and (body.icls.channel, body.icls.name),
    )
    commands.run(
        lambda game: EditBaseComms(
            find_control_point(game, viewer, cp_id), BaseCommsChanges(**changes)
        )
    )


class StanceRequest(BaseModel):
    enemy_id: UUID
    stance: CombatStance


@router.put(
    "/{cp_id}/stance",
    operation_id="set_stance",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def set_stance(
    cp_id: UUID,
    body: StanceRequest,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    commands.run(
        lambda game: SetFrontLineStance(
            find_control_point(game, viewer, cp_id),
            find_control_point(game, viewer, body.enemy_id),
            body.stance,
        )
    )


class TransferRequest(BaseModel):
    destination_id: UUID
    #: How many of each unit.
    units: dict[str, int]
    airlift: bool = False


@router.post(
    "/{cp_id}/transfers",
    operation_id="order_transfer",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def order_transfer(
    cp_id: UUID,
    body: TransferRequest,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    commands.run(
        lambda game: OrderTransfer(
            find_control_point(game, viewer, cp_id),
            find_control_point(game, viewer, body.destination_id),
            body.units,
            body.airlift,
        )
    )


class SuppliesRequest(BaseModel):
    destination_id: UUID
    #: Tonnes.
    fuel: float = 0
    munitions: float = 0
    #: How many of each guided weapon.
    weapons: dict[str, int] = {}
    airlift: bool = False


@router.post(
    "/{cp_id}/supplies",
    operation_id="send_supplies",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def send_supplies(
    cp_id: UUID,
    body: SuppliesRequest,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    commands.run(
        lambda game: SendSupplies(
            find_control_point(game, viewer, cp_id),
            find_control_point(game, viewer, body.destination_id),
            Stock(body.fuel, body.munitions, dict(body.weapons)),
            body.airlift,
        )
    )


@router.post(
    "/{cp_id}/cheats/runway",
    operation_id="cheat_runway",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def cheat_runway(
    cp_id: UUID,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    commands.run(
        lambda game: ToggleRunwayDamage(find_control_point(game, viewer, cp_id))
    )


@router.post(
    "/{cp_id}/cheats/capture",
    operation_id="cheat_capture",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def cheat_capture(
    cp_id: UUID,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    commands.run(lambda game: CaptureBase(find_control_point(game, viewer, cp_id)))


class FrontLineCheatRequest(BaseModel):
    enemy_id: UUID
    advance: bool


@router.post(
    "/{cp_id}/cheats/front-line",
    operation_id="cheat_front_line",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def cheat_front_line(
    cp_id: UUID,
    body: FrontLineCheatRequest,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    commands.run(
        lambda game: MoveFrontLine(
            find_control_point(game, viewer, cp_id),
            find_control_point(game, viewer, body.enemy_id),
            body.advance,
        )
    )
