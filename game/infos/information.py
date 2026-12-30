from __future__ import annotations

import datetime
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from game.theater.player import Player


class Information:
    """A line in the campaign's log.

    `side` says who may read it: one side, everyone (neutral), or only the admin
    (None, which includes every message from saves older than this field).

    The main text is written for the person running the campaign, who sees Blue as "us".
    `for_red` holds the title and text for Red's players where that would be wrong.
    """

    def __init__(
        self,
        title: str = "",
        text: str = "",
        turn: int = 0,
        side: Player | None = None,
        for_red: tuple[str, str] | None = None,
    ) -> None:
        self.title = title
        self.text = text
        self.turn = turn
        self.timestamp = datetime.datetime.now()
        self.side = side
        self.for_red = for_red

    def __setstate__(self, state: dict[str, Any]) -> None:
        state.setdefault("side", None)
        state.setdefault("for_red", None)
        self.__dict__.update(state)

    def __str__(self) -> str:
        return "[{}][{}] {} {}".format(
            (
                self.timestamp.strftime("%Y-%m-%d %H:%M:%S")
                if self.timestamp is not None
                else ""
            ),
            self.turn,
            self.title,
            self.text,
        )
