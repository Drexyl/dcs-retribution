"""Setting up a new campaign, which leaves the open one alone until it begins."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from starlette.responses import FileResponse, Response

from game import Game, persistency
from game.campaignhost import CampaignHost, NewGameDraft
from game.campaignhost.newgame import NewGameError
from game.commands.airwing import air_wing_file, change_faction, check_file_name
from game.commands.errors import InvalidCommandError, NotFoundError
from game.settings import Settings
from game.settings.editing import SettingError, load_from, save_to
from game.squadrons.airwingplan import (
    AirWingPlanError,
    apply_plans,
    load_config,
    save_config,
)
from game.theater import Player
from game.viewer import ADMIN_VIEWER
from ..airwing.models import AirWingSetupJs, SquadronPlanJs
from ..campaignsettings.models import CampaignSettingsJs, ChangeSettingRequest
from ..campaignsettings.routes import SettingsFileRequest, edit_for
from ..commands import CommandRunner, app_runner
from ..dependencies import GameContext
from ..factions.routes import FactionChangesRequest
from .models import CampaignJs, NewGameJs, NewGameRequest, SaveFactionRequest

router: APIRouter = APIRouter(prefix="/new-game")

NOTHING: dict[str, Any] = {
    "status_code": status.HTTP_204_NO_CONTENT,
    "response_class": Response,
}

T = TypeVar("T")


def require_draft(host: CampaignHost = Depends(GameContext.host)) -> NewGameDraft:
    draft = host.draft
    if draft is None:
        raise NotFoundError("No new campaign is being set up.")
    return draft


def require_choosing(host: CampaignHost) -> NewGameDraft:
    draft = host.require_draft()
    if draft.game is not None:
        raise InvalidCommandError("Go back to the choices before changing them.")
    return draft


def require_generated(draft: NewGameDraft) -> Game:
    if draft.game is None:
        raise InvalidCommandError("Generate the campaign first.")
    return draft.game


def refusing(action: Callable[[], T]) -> T:
    """Turns the reasons that the campaign's own code gives into refusals."""
    try:
        return action()
    except (NewGameError, SettingError, AirWingPlanError) as ex:
        raise InvalidCommandError(str(ex)) from ex
    except OSError as ex:
        raise InvalidCommandError("The file couldn't be used.") from ex


@router.get("", operation_id="get_new_game", response_model=NewGameJs)
def get_new_game(draft: NewGameDraft = Depends(require_draft)) -> NewGameJs:
    return NewGameJs.of(draft)


@router.post("", operation_id="start_new_game", **NOTHING)
def start(commands: CommandRunner = Depends(app_runner)) -> None:
    """Starts over if one was being set up already."""
    commands.run_app("start setting up a campaign", lambda host: host.start_draft())


@router.delete("", operation_id="discard_new_game", **NOTHING)
def discard(commands: CommandRunner = Depends(app_runner)) -> None:
    commands.run_app("give up the new campaign", lambda host: host.discard_draft())


@router.get(
    "/campaigns", operation_id="list_campaigns", response_model=list[CampaignJs]
)
def list_campaigns(
    draft: NewGameDraft = Depends(require_draft),
) -> list[CampaignJs]:
    return [CampaignJs.of(i, c) for i, c in draft.campaigns.items()]


@router.get(
    "/campaigns/{campaign_id}/picture",
    operation_id="get_campaign_picture",
    response_class=FileResponse,
)
def get_campaign_picture(
    campaign_id: str,
    draft: NewGameDraft = Depends(require_draft),
    host: CampaignHost = Depends(GameContext.host),
) -> FileResponse:
    campaign = draft.campaigns.get(campaign_id)
    if campaign is None:
        raise NotFoundError("There is no such campaign.")
    install_dir = host.installation.get_dcs_install_directory()
    choices = [campaign.fallback_icon_path]
    if install_dir and campaign.menu_thumbnail_dcs_relative_path is not None:
        thumbnail = Path(install_dir) / campaign.menu_thumbnail_dcs_relative_path
        choices.insert(0, thumbnail)
    for path in choices:
        if path.is_file():
            return FileResponse(path)
    raise NotFoundError("That campaign has no picture.")


@router.patch("", operation_id="edit_new_game", **NOTHING)
def edit(body: NewGameRequest, commands: CommandRunner = Depends(app_runner)) -> None:
    def change(host: CampaignHost) -> None:
        draft = require_choosing(host)
        if body.campaign_id is not None:
            draft.choose_campaign(body.campaign_id)
        if body.start_date is not None:
            draft.start_date = body.start_date
        if body.options is not None:
            draft.change_options(**body.options.model_dump(exclude_none=True))
        if body.mod is not None:
            draft.use_mod(body.mod, body.use_mod)

    commands.run_app("change the new campaign", lambda h: refusing(lambda: change(h)))


class ChooseFactionRequest(BaseModel):
    name: str = Field(max_length=300)


@router.put("/factions/{side}", operation_id="choose_new_faction", **NOTHING)
def choose_faction(
    side: Player,
    body: ChooseFactionRequest,
    commands: CommandRunner = Depends(app_runner),
) -> None:
    require_side(side)
    commands.run_app(
        f"choose {body.name} for {side.value}",
        lambda host: refusing(
            lambda: require_choosing(host).choose_faction(side, body.name)
        ),
    )


def require_side(side: Player) -> None:
    if side.is_neutral:
        raise InvalidCommandError("Neutral has no faction.")


@router.patch("/factions/{side}", operation_id="edit_new_faction", **NOTHING)
def edit_faction(
    side: Player,
    body: FactionChangesRequest,
    commands: CommandRunner = Depends(app_runner),
) -> None:
    require_side(side)
    commands.run_app(
        f"change the new {side.value} faction",
        lambda host: change_faction(
            require_choosing(host).factions[side], body.to_changes()
        ),
    )


@router.post("/factions/{side}/save", operation_id="save_new_faction", **NOTHING)
def save_faction(
    side: Player,
    body: SaveFactionRequest,
    commands: CommandRunner = Depends(app_runner),
) -> None:
    require_side(side)
    name = check_file_name(body.name)
    path = persistency.factions_dir() / f"{name}.json"
    commands.run_app(
        f"save the faction {name}",
        lambda host: refusing(
            lambda: require_choosing(host).save_faction(
                side, path, name, body.description, body.authors
            )
        ),
    )


# Settings


@router.get(
    "/settings", operation_id="get_new_settings", response_model=CampaignSettingsJs
)
def get_settings(draft: NewGameDraft = Depends(require_draft)) -> CampaignSettingsJs:
    return CampaignSettingsJs.of(draft.settings)


def _edit_settings(
    commands: CommandRunner, description: str, edit: Callable[[Settings], None]
) -> None:
    commands.run_app(
        description,
        lambda host: refusing(lambda: edit(require_choosing(host).settings)),
    )


@router.patch("/settings", operation_id="change_new_setting", **NOTHING)
def change_setting(
    body: ChangeSettingRequest, commands: CommandRunner = Depends(app_runner)
) -> None:
    _edit_settings(commands, f"set {body.id} for the new campaign", edit_for(body))


@router.post("/settings/load", operation_id="load_new_settings", **NOTHING)
def load_settings(
    body: SettingsFileRequest, commands: CommandRunner = Depends(app_runner)
) -> None:
    path = persistency.settings_dir() / f"{check_file_name(body.name)}.zip"
    _edit_settings(
        commands,
        f"load {path.name} for the new campaign",
        lambda settings: load_from(path, settings),
    )


@router.post("/settings/save", operation_id="save_new_settings", **NOTHING)
def save_settings(
    body: SettingsFileRequest, commands: CommandRunner = Depends(app_runner)
) -> None:
    path = persistency.settings_dir() / f"{check_file_name(body.name)}.zip"
    _edit_settings(
        commands,
        f"save the new campaign's settings as {path.name}",
        lambda settings: save_to(path, settings),
    )


@router.post("/settings/defaults", operation_id="reset_new_settings", **NOTHING)
def reset_settings(commands: CommandRunner = Depends(app_runner)) -> None:
    commands.run_app(
        "use the default settings for the new campaign",
        lambda host: refusing(lambda: require_choosing(host).load_default_settings()),
    )


# Generating


@router.post("/generate", operation_id="generate_new_game", **NOTHING)
def generate(commands: CommandRunner = Depends(app_runner)) -> None:
    commands.run_app("generate a campaign", lambda host: host.generate_draft())


@router.post("/back", operation_id="reopen_new_game", **NOTHING)
def back(commands: CommandRunner = Depends(app_runner)) -> None:
    """Forgets what was generated, to change the choices."""
    commands.run_app("change the new campaign's choices", lambda h: h.reopen_draft())


@router.get("/air-wing", operation_id="get_new_air_wing", response_model=AirWingSetupJs)
def get_air_wing(
    side: Player, draft: NewGameDraft = Depends(require_draft)
) -> AirWingSetupJs:
    require_side(side)
    game = require_generated(draft)
    return AirWingSetupJs.of(game.coalition_for(side), in_campaign=False)


class NewAirWingFileRequest(BaseModel):
    side: Player
    name: str = Field(max_length=100)


@router.post(
    "/air-wing/load",
    operation_id="load_new_air_wing",
    response_model=list[SquadronPlanJs],
)
def load_air_wing(
    body: NewAirWingFileRequest, commands: CommandRunner = Depends(app_runner)
) -> list[SquadronPlanJs]:
    """Works out what the saved air wing would be like. Nothing is changed yet."""
    require_side(body.side)
    path = air_wing_file(body.name)
    plans = commands.run_app(
        f"look at the saved air wing {body.name}",
        lambda host: refusing(
            lambda: load_config(
                require_generated(host.require_draft()).coalition_for(body.side), path
            )
        ),
    )
    return [SquadronPlanJs.of(plan, False) for plan in plans]


class NewAirWingRequest(BaseModel):
    side: Player
    squadrons: list[SquadronPlanJs]


class SaveNewAirWingRequest(NewAirWingRequest):
    name: str = Field(max_length=100)


@router.post("/air-wing/save", operation_id="save_new_air_wing", **NOTHING)
def save_air_wing(
    body: SaveNewAirWingRequest, commands: CommandRunner = Depends(app_runner)
) -> None:
    require_side(body.side)
    path = air_wing_file(body.name)

    def save(host: CampaignHost) -> None:
        game = require_generated(host.require_draft())
        plans = [s.to_plan(game, ADMIN_VIEWER) for s in body.squadrons]
        save_config(game.coalition_for(body.side), plans, path)

    commands.run_app(
        f"save an air wing as {body.name}", lambda host: refusing(lambda: save(host))
    )


class BeginRequest(BaseModel):
    #: A side that isn't given keeps what was generated.
    air_wings: list[NewAirWingRequest] = []


@router.post("/begin", operation_id="begin_new_game", **NOTHING)
def begin(body: BeginRequest, commands: CommandRunner = Depends(app_runner)) -> None:
    """Closes the open campaign without saving it."""

    def configure(game: Game) -> None:
        planned = [
            (
                game.coalition_for(wing.side),
                [s.to_plan(game, ADMIN_VIEWER) for s in wing.squadrons],
            )
            for wing in body.air_wings
        ]
        for coalition, plans in planned:
            apply_plans(coalition, plans)

    commands.run_app("begin the new campaign", lambda h: h.begin_draft(configure))
