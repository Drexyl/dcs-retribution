"""What only the page in the app's own window can ask for."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from starlette.responses import Response

from ..commands import CommandRunner, app_runner
from ..dependencies import QtCallbacks, QtContext

router: APIRouter = APIRouter(prefix="/qt")


class PickFolderRequest(BaseModel):
    title: str = Field(max_length=100)
    current: str = Field(max_length=1000)


@router.post("/pick-folder", operation_id="pick_folder", response_model=str | None)
def pick_folder(
    body: PickFolderRequest,
    qt: QtCallbacks = Depends(QtContext.get),
    commands: CommandRunner = Depends(app_runner),
) -> str | None:
    """Returns null if the user changed their mind."""
    return commands.run_app(
        "choose a folder", lambda _: qt.pick_folder(body.title, body.current)
    )


@router.post("/open", operation_id="open_elsewhere", response_model=bool)
def open_elsewhere(
    qt: QtCallbacks = Depends(QtContext.get),
    commands: CommandRunner = Depends(app_runner),
) -> bool:
    """Lets the user find a save in any folder."""
    return commands.run_app("open a save from a folder", lambda _: qt.open_elsewhere())


@router.post("/save", operation_id="save_elsewhere", response_model=bool)
def save_elsewhere(
    qt: QtCallbacks = Depends(QtContext.get),
    commands: CommandRunner = Depends(app_runner),
) -> bool:
    return commands.run_app("save in another folder", lambda _: qt.save_elsewhere())


@router.post(
    "/exit",
    operation_id="exit_app",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def exit_app(
    qt: QtCallbacks = Depends(QtContext.get),
    commands: CommandRunner = Depends(app_runner),
) -> None:
    commands.run_app("close the app", lambda _: qt.close())
