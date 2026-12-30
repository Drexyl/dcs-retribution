"""The base for everything a user can do to a campaign.

Commands know nothing about Qt or the web server. Both run the same commands, so a rule
only has to be right in one place.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import ClassVar, TYPE_CHECKING
from uuid import UUID

from game.viewer import Permission, Viewer
from game.sim.gameupdateevents import GameUpdateEvents
from game.theater.player import Player
from .errors import NotAllowedError

if TYPE_CHECKING:
    from game import Game


@dataclass
class CommandContext:
    game: Game
    viewer: Viewer
    #: The current time in the simulation.
    now: datetime
    #: Changes to announce. Whoever runs the command publishes them.
    events: GameUpdateEvents = field(default_factory=GameUpdateEvents)


class Command(ABC):
    permission: ClassVar[Permission]

    @property
    @abstractmethod
    def side(self) -> Player | None:
        """The side being changed. None (or neutral) restricts it to the admin."""

    @property
    def target_id(self) -> UUID | None:
        """The object whose revision guards this command, if it has one."""
        return None

    @abstractmethod
    def describe(self) -> str:
        """A short description for the audit log."""

    @abstractmethod
    def _apply(self, context: CommandContext) -> None:
        """Validates fully, then makes the change. Raise CommandError to refuse."""

    def run(self, context: CommandContext) -> None:
        if not context.viewer.may(self.permission, self.side):
            raise NotAllowedError("Your account isn't allowed to do that.")
        self._apply(context)
