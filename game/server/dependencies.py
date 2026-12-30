from __future__ import annotations

from typing import Callable, TYPE_CHECKING

from fastapi import HTTPException, status

from game.theater import ControlPoint, MissionTarget, Player, TheaterGroundObject
from .desktop import DesktopAction, DesktopState

if TYPE_CHECKING:
    from game import Game
    from game.ato import Flight, Package
    from game.commands.dispatcher import CommandDispatcher
    from game.sim.simspeedsetting import SimSpeedSetting
    from qt_ui.models import GameModel


class GameContext:
    _game_model: GameModel
    _dispatcher: CommandDispatcher | None = None

    @classmethod
    def set_model(cls, game_model: GameModel) -> None:
        cls._game_model = game_model

    @classmethod
    def get(cls) -> Game | None:
        return cls._game_model.game

    @classmethod
    def require(cls) -> Game:
        if cls._game_model.game is None:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND, detail="No campaign is loaded."
            )
        return cls._game_model.game

    @classmethod
    def set_dispatcher(cls, dispatcher: CommandDispatcher) -> None:
        cls._dispatcher = dispatcher

    @classmethod
    def close_dispatcher(cls) -> None:
        if cls._dispatcher is not None:
            cls._dispatcher.close()

    @classmethod
    def dispatcher(cls) -> CommandDispatcher:
        """Runs changes to the game. Routes must not make them any other way."""
        if cls._dispatcher is None:
            raise RuntimeError("GameContext has no dispatcher set")
        return cls._dispatcher


class QtCallbacks:
    def __init__(
        self,
        create_new_package: Callable[[MissionTarget], None],
        show_tgo_info: Callable[[TheaterGroundObject], None],
        show_control_point_info: Callable[[ControlPoint], None],
        select_flight: Callable[[Flight], None],
        edit_package: Callable[[Package, Player], None],
        edit_flight: Callable[[Flight], None],
        show_ato: Callable[[Player], None],
        run_action: Callable[[DesktopAction, int | None], None],
        set_sim_speed: Callable[[SimSpeedSetting], None],
        state: Callable[[], DesktopState],
    ) -> None:
        self.create_new_package = create_new_package
        self.show_tgo_info = show_tgo_info
        self.show_control_point_info = show_control_point_info
        self.select_flight = select_flight
        self.edit_package = edit_package
        self.edit_flight = edit_flight
        self.show_ato = show_ato
        self.run_action = run_action
        self.set_sim_speed = set_sim_speed
        self.state = state


class QtContext:
    _callbacks: QtCallbacks

    @classmethod
    def set_callbacks(cls, callbacks: QtCallbacks) -> None:
        cls._callbacks = callbacks

    @classmethod
    def get(cls) -> QtCallbacks:
        if cls._callbacks is None:
            raise RuntimeError("QtContext has no callbacks set")
        return cls._callbacks
