"""The open campaign's settings, plugins and cheats."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from starlette.responses import Response

from game import Game, persistency
from game.commands.airwing import check_file_name
from game.commands.errors import InvalidCommandError
from game.commands.settings import MONEY_CHEATS, ChangeSettings, CheatMoney
from game.settings import Settings
from game.settings.editing import (
    change_plugin,
    change_setting,
    list_files,
    load_defaults,
    load_from,
    save_to,
)
from ..commands import CommandRunner, app_runner, command_runner
from ..dependencies import GameContext
from .models import CampaignSettingsJs, ChangeSettingRequest

router: APIRouter = APIRouter(prefix="/settings")

NOTHING: dict[str, Any] = {
    "status_code": status.HTTP_204_NO_CONTENT,
    "response_class": Response,
}


def edit_for(body: ChangeSettingRequest) -> Callable[[Settings], None]:
    change = change_plugin if body.plugin else change_setting
    return lambda settings: change(settings, body.id, body.value)


@router.get("", operation_id="get_settings", response_model=CampaignSettingsJs)
def get_settings(game: Game = Depends(GameContext.require)) -> CampaignSettingsJs:
    return CampaignSettingsJs.of(game.settings)


@router.patch("", operation_id="change_setting", **NOTHING)
def change(
    body: ChangeSettingRequest, commands: CommandRunner = Depends(command_runner)
) -> None:
    commands.run_this_turn(
        lambda game: ChangeSettings(
            edit_for(body), f"change the setting {body.id} to {body.value}"
        )
    )


@router.get("/files", operation_id="list_settings_files", response_model=list[str])
def list_settings_files() -> list[str]:
    return list_files(persistency.settings_dir())


class SettingsFileRequest(BaseModel):
    name: str = Field(max_length=100)


@router.post("/save", operation_id="save_settings", **NOTHING)
def save_settings(
    body: SettingsFileRequest, commands: CommandRunner = Depends(app_runner)
) -> None:
    """Writes the open campaign's settings to a file, for use in others."""
    path = persistency.settings_dir() / f"{check_file_name(body.name)}.zip"

    def save(settings: Settings | None) -> None:
        if settings is None:
            raise InvalidCommandError("No campaign is loaded.")
        try:
            save_to(path, settings)
        except OSError as ex:
            raise InvalidCommandError("The file couldn't be written.") from ex

    commands.run_app(
        f"save the settings as {path.name}",
        lambda host: save(None if host.game is None else host.game.settings),
    )


@router.post("/load", operation_id="load_settings", **NOTHING)
def load_settings(
    body: SettingsFileRequest, commands: CommandRunner = Depends(command_runner)
) -> None:
    path = persistency.settings_dir() / f"{check_file_name(body.name)}.zip"
    commands.run_this_turn(
        lambda game: ChangeSettings(
            lambda settings: load_from(path, settings), f"load settings {path.name}"
        )
    )


@router.post("/load-defaults", operation_id="load_default_settings", **NOTHING)
def load_default_settings(commands: CommandRunner = Depends(command_runner)) -> None:
    folder = persistency.settings_dir()
    commands.run_this_turn(
        lambda game: ChangeSettings(
            lambda settings: load_defaults(folder, settings),
            "load the default settings",
        )
    )


@router.get("/money", operation_id="list_money_cheats", response_model=list[int])
def list_money_cheats() -> list[int]:
    return list(MONEY_CHEATS)


class MoneyRequest(BaseModel):
    amount: int


@router.post("/money", operation_id="cheat_money", **NOTHING)
def cheat_money(
    body: MoneyRequest, commands: CommandRunner = Depends(command_runner)
) -> None:
    commands.run_this_turn(lambda game: CheatMoney(body.amount))
