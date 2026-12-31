from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from fastapi import HTTPException, status

if TYPE_CHECKING:
    from game import Game
    from game.commands.dispatcher import CommandDispatcher
    from game.campaignhost import CampaignHost


class GameContext:
    _host: CampaignHost
    _dispatcher: CommandDispatcher | None = None

    @classmethod
    def set_host(cls, host: CampaignHost) -> None:
        cls._host = host

    @classmethod
    def host(cls) -> CampaignHost:
        return cls._host

    @classmethod
    def get(cls) -> Game | None:
        return cls._host.game

    @classmethod
    def require(cls) -> Game:
        # Read once, since the campaign may be closed meanwhile.
        game = cls._host.game
        if game is None:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND, detail="No campaign is loaded."
            )
        return game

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


@dataclass(frozen=True)
class QtCallbacks:
    """What only the app's own window can do. Call these on the main thread."""

    #: Takes a title and the folder to start in.
    pick_folder: Callable[[str, str], str | None]
    #: These return False if the user changed their mind.
    open_elsewhere: Callable[[], bool]
    save_elsewhere: Callable[[], bool]
    close: Callable[[], None]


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
