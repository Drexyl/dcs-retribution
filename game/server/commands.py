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
from .auth.context import AuthContext
from .auth.dependencies import client_address, current_session
from .auth.sessions import Session
from .dependencies import GameContext

if TYPE_CHECKING:
    from game import Game

C = TypeVar("C", bound=Command)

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
        account = self.session.account.value
        if self.session.viewing_as is not None:
            account = f"{account} as {viewer.account.value}"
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
