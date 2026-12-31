"""Connects API routes to the campaign's commands."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, TypeVar

from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.responses import JSONResponse

from game.commands.command import Command
from game.commands.errors import (
    BusyError,
    CommandError,
    InvalidCommandError,
    NotAllowedError,
    NotFoundError,
    StaleRevisionError,
)
from game.viewer import Permission, Viewer
from .auth.context import AuthContext
from .auth.dependencies import client_address, current_session
from .auth.sessions import Session
from .dependencies import GameContext

if TYPE_CHECKING:
    from game import Game
    from game.campaignhost import CampaignHost

C = TypeVar("C", bound=Command)
T = TypeVar("T")

STATUS_CODES: dict[type[CommandError], int] = {
    NotFoundError: status.HTTP_404_NOT_FOUND,
    NotAllowedError: status.HTTP_403_FORBIDDEN,
    InvalidCommandError: status.HTTP_400_BAD_REQUEST,
    StaleRevisionError: status.HTTP_409_CONFLICT,
    BusyError: status.HTTP_503_SERVICE_UNAVAILABLE,
}


async def command_error_handler(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, CommandError)
    return JSONResponse(
        {"detail": str(error)},
        STATUS_CODES.get(type(error), status.HTTP_400_BAD_REQUEST),
    )


class CommandRunner:
    """Runs one request's command and records it in the audit log."""

    def __init__(self, session: Session, address: str, revision: str) -> None:
        self.session = session
        self.address = address
        self.revision = revision

    def run(self, build: Callable[[Game], C]) -> C:
        """Returns the command, which may hold what it created."""
        # Taken once, so "view as" changing meanwhile can't mix two identities.
        viewer = self.session.viewer
        account = self._account_name(viewer)
        audit = AuthContext.get().audit
        try:
            command, description = GameContext.dispatcher().execute(
                build, viewer, self.revision
            )
        except CommandError as ex:
            audit.record("command", account, self.address, False, str(ex))
            raise
        audit.record("command", account, self.address, True, description)
        return command

    def _account_name(self, viewer: Viewer) -> str:
        account = self.session.account.value
        if self.session.viewing_as is not None:
            return f"{account} as {viewer.account.value}"
        return account

    def run_app(self, description: str, action: Callable[[CampaignHost], T]) -> T:
        """Runs something that isn't a change to the open campaign's plan.

        Only the admin may, and the host itself refuses what can't be done now.
        """
        viewer = self.session.viewer
        account = self._account_name(viewer)
        audit = AuthContext.get().audit
        try:
            if not viewer.has(Permission.ADMINISTER):
                raise NotAllowedError("Your account isn't allowed to do that.")
            host = GameContext.host()
            result = GameContext.dispatcher().call(lambda: action(host))
        except CommandError as ex:
            audit.record("command", account, self.address, False, str(ex))
            raise
        audit.record("command", account, self.address, True, description)
        return result

    def run_this_turn(self, build: Callable[[Game], C]) -> C:
        """For commands without an object whose revision could guard them.

        The If-Match header holds the number of the turn the user was looking at.
        """

        def build_if_current(game: Game) -> C:
            if self.revision != str(game.turn):
                raise StaleRevisionError(
                    "A new turn has started since you last looked."
                )
            return build(game)

        return self.run(build_if_current)


async def app_runner(
    request: Request, session: Session = Depends(current_session)
) -> CommandRunner:
    """For run_app, which has no object whose revision matters."""
    return CommandRunner(session, client_address(request), "")


async def command_runner(
    request: Request,
    session: Session = Depends(current_session),
    if_match: str = Header(default=""),
) -> CommandRunner:
    """Requires the If-Match header, holding the revision the user was looking at."""
    if not if_match:
        raise HTTPException(
            status.HTTP_428_PRECONDITION_REQUIRED,
            detail="Send the object's revision in the If-Match header.",
        )
    return CommandRunner(session, client_address(request), if_match.strip().strip('"'))
