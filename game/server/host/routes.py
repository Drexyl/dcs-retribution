"""Running the campaign as a whole: files, turns, missions and the app itself."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from starlette.responses import Response

from game import APP_NAME, Game, VERSION, about, persistency
from game.campaignhost import CampaignHost, LateStarts
from game.commands.airwing import check_file_name
from game.commands.errors import (
    InvalidCommandError,
    NotFoundError,
    StaleRevisionError,
)
from game.commands.settings import ChangeNotes
from game.commands.turn import SetAutomaticPlanning
from game.dcsserver import Action
from game.logbuffer import LogBuffer
from game.sim.simspeedsetting import SimSpeedSetting
from game.theater import Player
from ..auth import Viewer, current_viewer
from ..commands import CommandRunner, app_runner, command_runner
from ..dependencies import GameContext
from ..lookups import find_coalition
from .details import DetailedDebriefingJs
from .models import (
    AboutJs,
    ConditionsJs,
    CreditJs,
    DcsServerJs,
    HostStateJs,
    MissionReportJs,
    PreferencesJs,
    SaveFileJs,
    TakeOffProblemsJs,
    TurnStrengthJs,
    WeatherChoiceJs,
)

router: APIRouter = APIRouter(prefix="/host")

SAVE_SUFFIXES = (".retribution", ".liberation")

#: The rest is in the logs folder.
MAX_LOG_CHARACTERS = 300_000

NOTHING: dict[str, Any] = {
    "status_code": status.HTTP_204_NO_CONTENT,
    "response_class": Response,
}


@router.get("/state", operation_id="get_host_state", response_model=HostStateJs)
def get_state(
    host: CampaignHost = Depends(GameContext.host),
    viewer: Viewer = Depends(current_viewer),
) -> HostStateJs:
    return HostStateJs.for_viewer(host, viewer)


# Saves


def save_files() -> list[Path]:
    return [p for p in persistency.save_dir().iterdir() if p.suffix in SAVE_SUFFIXES]


@router.get("/saves", operation_id="list_saves", response_model=list[SaveFileJs])
def list_saves() -> list[SaveFileJs]:
    """The newest first."""
    saves = [
        SaveFileJs(name=p.name, modified=datetime.fromtimestamp(p.stat().st_mtime))
        for p in save_files()
        # An interrupted save.
        if p.name != "tmpsave.retribution"
    ]
    return sorted(saves, key=lambda s: s.modified, reverse=True)


class OpenSaveRequest(BaseModel):
    name: str = Field(max_length=300)


@router.post("/open", operation_id="open_save", **NOTHING)
def open_save(
    body: OpenSaveRequest, commands: CommandRunner = Depends(app_runner)
) -> None:
    path = next((p for p in save_files() if p.name == body.name), None)
    if path is None:
        raise NotFoundError("There is no such save.")
    commands.run_app(f"open {path.name}", lambda host: host.open_file(path))


class SaveRequest(BaseModel):
    #: Null to save to the file that is open.
    name: str | None = Field(default=None, max_length=100)
    overwrite: bool = False


@router.post("/save", operation_id="save_campaign", **NOTHING)
def save(body: SaveRequest, commands: CommandRunner = Depends(app_runner)) -> None:
    path = None
    if body.name is not None:
        name = check_file_name(body.name.removesuffix(".retribution"))
        path = persistency.save_dir() / f"{name}.retribution"
        if path.exists() and not body.overwrite:
            raise InvalidCommandError("There already is a save with that name.")
    what = "the campaign" if path is None else f"as {path.name}"
    commands.run_app(f"save {what}", lambda host: host.save(path))


# Turns and missions


class TurnRequest(BaseModel):
    #: The turn that the user was looking at, so a double click can't end two.
    turn: int


@router.post("/pass-turn", operation_id="pass_turn", **NOTHING)
def pass_turn(body: TurnRequest, commands: CommandRunner = Depends(app_runner)) -> None:
    commands.run_app(f"end turn {body.turn}", lambda host: host.pass_turn(body.turn))


class TakeOffRequest(TurnRequest):
    #: Set after confirming what the first attempt warned about.
    without_players: bool = False
    late_starts: LateStarts | None = None


@router.post("/take-off", operation_id="take_off", response_model=TakeOffProblemsJs)
def take_off(
    body: TakeOffRequest, commands: CommandRunner = Depends(app_runner)
) -> TakeOffProblemsJs:
    problems = commands.run_app(
        f"take off in turn {body.turn}",
        lambda host: host.take_off(body.turn, body.without_players, body.late_starts),
    )
    return TakeOffProblemsJs.of(problems)


class ResultsRequest(BaseModel):
    #: The contents of DCS's state.json.
    state: dict[str, Any]


@router.post("/results", operation_id="submit_results", **NOTHING)
def submit_results(
    body: ResultsRequest, commands: CommandRunner = Depends(app_runner)
) -> None:
    commands.run_app(
        "submit mission results", lambda host: host.submit_results(body.state)
    )


@router.post("/accept-results", operation_id="accept_results", **NOTHING)
def accept_results(
    body: TurnRequest, commands: CommandRunner = Depends(app_runner)
) -> None:
    commands.run_app(
        "accept the mission results", lambda host: host.accept_results(body.turn)
    )


@router.post("/abort-mission", operation_id="abort_mission", **NOTHING)
def abort_mission(commands: CommandRunner = Depends(app_runner)) -> None:
    commands.run_app("give up the mission", lambda host: host.abort_mission())


@router.get("/dcs-server", operation_id="get_dcs_server", response_model=DcsServerJs)
def get_dcs_server(host: CampaignHost = Depends(GameContext.host)) -> DcsServerJs:
    return DcsServerJs.of(host.dcs_server)


class ServerOrderRequest(BaseModel):
    action: Action


@router.post("/dcs-server", operation_id="control_dcs_server", **NOTHING)
def control_dcs_server(
    body: ServerOrderRequest, commands: CommandRunner = Depends(app_runner)
) -> None:
    commands.run_app(
        f"{body.action.value} the mission on the DCS server",
        lambda host: host.dcs_server.give(body.action),
    )


@router.post("/dcs-server-hook", operation_id="install_dcs_server_hook", **NOTHING)
def install_dcs_server_hook(commands: CommandRunner = Depends(app_runner)) -> None:
    commands.run_app(
        "install the DCS server control", lambda host: host.dcs_server.install_hook()
    )


class SimSpeedRequest(BaseModel):
    speed: int


@router.put("/sim-speed", operation_id="set_sim_speed", **NOTHING)
def set_sim_speed(
    body: SimSpeedRequest, commands: CommandRunner = Depends(app_runner)
) -> None:
    try:
        speed = SimSpeedSetting.from_factor(body.speed)
    except ValueError:
        raise InvalidCommandError("That isn't one of the speeds.")
    commands.run_app(
        f"set the simulation speed to {body.speed}",
        lambda host: host.set_speed(speed),
    )


@router.get(
    "/debriefing", operation_id="get_debriefing", response_model=MissionReportJs | None
)
def get_debriefing(
    host: CampaignHost = Depends(GameContext.host),
    viewer: Viewer = Depends(current_viewer),
) -> MissionReportJs | None:
    report, game = host.last_report, host.game
    if report is None:
        return None
    return MissionReportJs.for_viewer(report, game, viewer)


@router.get(
    "/debriefing/details",
    operation_id="get_detailed_debriefing",
    response_model=DetailedDebriefingJs | None,
)
def get_detailed_debriefing(
    host: CampaignHost = Depends(GameContext.host),
    viewer: Viewer = Depends(current_viewer),
) -> DetailedDebriefingJs | None:
    """Null if DCS's own log of the last mission wasn't found."""
    report, record, game = host.last_report, host.last_record, host.game
    if report is None or record is None:
        return None
    return DetailedDebriefingJs.for_viewer(record, report.turn, game, viewer)


@router.post("/pretense", operation_id="generate_pretense", response_model=str)
def generate_pretense(commands: CommandRunner = Depends(app_runner)) -> str:
    """Returns the name of the mission file."""
    return commands.run_app(
        "generate a Pretense campaign", lambda host: host.generate_pretense()
    ).name


@router.get("/conditions", operation_id="get_conditions", response_model=ConditionsJs)
def get_conditions(game: Game = Depends(GameContext.require)) -> ConditionsJs:
    return ConditionsJs.of(game)


class ConditionsRequest(TurnRequest):
    start: datetime
    weather: WeatherChoiceJs


@router.put("/conditions", operation_id="set_conditions", **NOTHING)
def set_conditions(
    body: ConditionsRequest, commands: CommandRunner = Depends(app_runner)
) -> None:
    # The campaign's times are local, without a zone.
    start = body.start.replace(tzinfo=None)
    choice = body.weather.to_choice()
    commands.run_app(
        "change the time and weather",
        lambda host: host.change_conditions(body.turn, start, choice),
    )


class AutomaticPlanningRequest(BaseModel):
    automatic: bool


@router.put(
    "/automatic-planning/{side}", operation_id="set_automatic_planning", **NOTHING
)
def set_automatic_planning(
    side: Player,
    body: AutomaticPlanningRequest,
    viewer: Viewer = Depends(current_viewer),
    commands: CommandRunner = Depends(command_runner),
) -> None:
    commands.run_this_turn(
        lambda game: SetAutomaticPlanning(
            find_coalition(game, viewer, side), body.automatic
        )
    )


# Everything else


class NotesJs(BaseModel):
    notes: str = Field(max_length=100_000)

    class Config:
        title = "Notes"


@router.get("/notes", operation_id="get_notes", response_model=NotesJs)
def get_notes(game: Game = Depends(GameContext.require)) -> NotesJs:
    return NotesJs(notes=game.notes)


class SetNotesRequest(NotesJs):
    #: The notes as they were when the editing began.
    before: str


@router.put("/notes", operation_id="set_notes", **NOTHING)
def set_notes(
    body: SetNotesRequest, commands: CommandRunner = Depends(command_runner)
) -> None:
    def build(game: Game) -> ChangeNotes:
        if game.notes != body.before:
            raise StaleRevisionError(
                "Someone else changed the notes. Open them again to see how."
            )
        return ChangeNotes(body.notes)

    commands.run_this_turn(build)


@router.get(
    "/statistics", operation_id="get_statistics", response_model=list[TurnStrengthJs]
)
def get_statistics(
    game: Game = Depends(GameContext.require),
    viewer: Viewer = Depends(current_viewer),
) -> list[TurnStrengthJs]:
    return TurnStrengthJs.all_for(game, viewer)


@router.get("/logs", operation_id="get_logs", response_model=str)
def get_logs() -> str:
    log = LogBuffer.find()
    return "" if log is None else log.text()[-MAX_LOG_CHARACTERS:]


@router.delete("/logs", operation_id="clear_logs", **NOTHING)
def clear_logs() -> None:
    """Only clears what is shown, not the files."""
    log = LogBuffer.find()
    if log is not None:
        log.clear()


@router.get("/about", operation_id="get_about", response_model=AboutJs)
def get_about() -> AboutJs:
    return AboutJs(
        app_name=APP_NAME,
        version=VERSION,
        history=about.HISTORY,
        repository=about.REPOSITORY,
        contributors=list(about.CONTRIBUTORS),
        credits=[
            CreditJs(name=c.name, reason=c.reason, url=c.url) for c in about.CREDITS
        ],
    )


@router.post("/layouts/import", operation_id="import_layouts", **NOTHING)
def import_layouts(commands: CommandRunner = Depends(app_runner)) -> None:
    commands.run_app("import layouts", lambda host: host.import_layouts())


@router.get(
    "/preferences", operation_id="get_preferences", response_model=PreferencesJs
)
def get_preferences(
    host: CampaignHost = Depends(GameContext.host),
) -> PreferencesJs:
    installation = host.installation
    return PreferencesJs(
        saved_game_dir=str(installation.get_saved_game_dir()),
        install_dir=str(installation.get_dcs_install_directory()),
        prefer_liberation_payloads=installation.prefer_liberation_payloads(),
        setup_on_every_start=installation.setup_preferences_on_every_start(),
        server_port=installation.server_port(),
    )


class PreferencesRequest(PreferencesJs):
    #: Set after confirming that DCS can't be found there.
    without_dcs: bool = False


@router.put("/preferences", operation_id="set_preferences", **NOTHING)
def set_preferences(
    body: PreferencesRequest, commands: CommandRunner = Depends(app_runner)
) -> None:
    if not body.saved_game_dir or not Path(body.saved_game_dir).is_dir():
        raise InvalidCommandError("The saved games folder doesn't exist.")
    if not body.without_dcs and not (
        body.install_dir and (Path(body.install_dir) / "Scripts").is_dir()
    ):
        raise InvalidCommandError("DCS isn't installed in that folder.")

    def change(host: CampaignHost) -> None:
        host.installation.setup(
            body.saved_game_dir,
            body.install_dir,
            body.prefer_liberation_payloads,
            body.setup_on_every_start,
            body.server_port,
        )
        host.installation.save_config()

    commands.run_app("change the preferences", change)
