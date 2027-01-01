from __future__ import annotations

from datetime import datetime
from pathlib import Path

from dcs.cloud_presets import CLOUD_PRESETS
from pydantic import BaseModel, Field

from game import APP_NAME, Game, VERSION
from game.campaignhost import CampaignHost, MissionPhase, TakeOffProblems
from game.dcsserver import Action, HookState, ServerState
from game.dcsserver.control import shipped_version
from game.debriefingreport import Loss, MissionReport, PilotNews, SideResults
from game.game import TurnState
from game.intel.knowledge import knows_strength
from game.sim.simspeedsetting import SimSpeedSetting
from game.theater import Player
from game.viewer import Permission, Viewer
from game.weather.editing import (
    BASE_LIMITS,
    DENSITY_LIMITS,
    KINDS_WITH_PRESETS,
    PRECIPITATIONS,
    THICKNESS_LIMITS,
    WeatherChoice,
    WeatherKind,
    choice_for,
)


class LossJs(BaseModel):
    name: str
    count: int

    class Config:
        title = "Loss"

    @staticmethod
    def all_of(losses: tuple[Loss, ...]) -> list[LossJs]:
        return [LossJs(name=x.name, count=x.count) for x in losses]


class PilotNewsJs(BaseModel):
    name: str
    squadron: str
    aircraft: str
    held_at: str | None

    class Config:
        title = "PilotNews"

    @staticmethod
    def all_of(pilots: tuple[PilotNews, ...]) -> list[PilotNewsJs]:
        return [
            PilotNewsJs(
                name=p.name,
                squadron=p.squadron,
                aircraft=p.aircraft,
                held_at=p.held_at,
            )
            for p in pilots
        ]


class SideResultsJs(BaseModel):
    side: Player
    country: str
    totals: list[LossJs]
    losses: list[LossJs]
    rescued: list[PilotNewsJs]
    captured: list[PilotNewsJs]
    #: False if fog of war hides some of it.
    complete: bool

    class Config:
        title = "SideResults"

    @staticmethod
    def of(results: SideResults) -> SideResultsJs:
        return SideResultsJs(
            side=results.side,
            country=results.country,
            totals=LossJs.all_of(results.totals),
            losses=LossJs.all_of(results.losses),
            rescued=PilotNewsJs.all_of(results.rescued),
            captured=PilotNewsJs.all_of(results.captured),
            complete=results.complete,
        )


class MissionReportJs(BaseModel):
    turn: int
    #: The viewer's own side first.
    sides: list[SideResultsJs]

    class Config:
        title = "MissionReport"

    @staticmethod
    def for_viewer(
        report: MissionReport, game: Game | None, viewer: Viewer
    ) -> MissionReportJs:
        own = Player.RED if viewer.side is Player.RED else Player.BLUE
        return MissionReportJs(
            turn=report.turn,
            sides=[
                SideResultsJs.of(report.of(game, side, viewer.intel_side))
                for side in (own, own.opponent)
            ],
        )


class HostStateJs(BaseModel):
    """What the app is doing. Fields for the admin are empty for anyone else."""

    app_name: str
    version: str
    turn: int | None
    phase: MissionPhase
    #: What DCS has reported about the mission being flown.
    results: MissionReportJs | None
    #: Whether there is a debriefing of an earlier mission.
    has_debriefing: bool
    #: "win" or "loss" (for Blue) after the campaign that was open has ended.
    ending: str | None
    #: The save that is open, without its folder.
    file_name: str | None
    #: "none", "choosing" or "generated".
    new_game: str
    notice: str | None
    show_sim_speed: bool
    #: How many times faster than real time the simulation runs. 0 is paused.
    sim_speed: int
    sim_speeds: list[int]

    class Config:
        title = "HostState"

    @staticmethod
    def for_viewer(host: CampaignHost, viewer: Viewer) -> HostStateJs:
        game, loop, draft = host.game, host.game_loop, host.draft
        mission, ending = host.mission, host.ending
        is_admin = viewer.has(Permission.ADMINISTER)
        new_game = "none"
        if draft is not None and is_admin:
            new_game = "choosing" if draft.game is None else "generated"
        results = None
        if mission.results is not None and is_admin:
            results = MissionReportJs.for_viewer(mission.results, game, viewer)
        return HostStateJs(
            app_name=APP_NAME,
            version=VERSION,
            turn=None if game is None else game.turn,
            phase=mission.phase,
            results=results,
            has_debriefing=host.last_report is not None,
            ending=(
                None if ending is None else "win" if ending is TurnState.WIN else "loss"
            ),
            file_name=(
                Path(game.savepath).name
                if is_admin and game is not None and game.savepath
                else None
            ),
            new_game=new_game,
            notice=host.notice if is_admin else None,
            show_sim_speed=is_admin and host.show_sim_speed,
            sim_speed=(0 if loop is None else loop.timer.simulation_speed.speed_factor),
            sim_speeds=[s.speed_factor for s in SimSpeedSetting],
        )


class DcsServerJs(BaseModel):
    state: ServerState
    hook: HookState
    #: Where the hook is, or will be.
    hook_path: str
    #: DCS has loaded another version of the hook than the one that is installed.
    restart_needed: bool
    mission: str | None
    #: It is the file that the campaign writes.
    runs_campaign: bool
    #: Changes whenever a mission starts.
    run: int
    #: Loading has failed, and only stopping the server helps.
    stuck: bool
    #: How long the mission has been running.
    seconds: int
    players: int
    waiting_for: Action | None
    problem: str | None
    #: There is a mission for this turn.
    can_start: bool

    class Config:
        title = "DcsServer"

    @staticmethod
    def of(host: CampaignHost) -> DcsServerJs:
        server, phase = host.dcs_server, host.mission.phase
        status, hook = server.status(), server.hook_state()
        return DcsServerJs(
            state=status.state,
            hook=hook,
            hook_path=server.describe_hook_path(),
            restart_needed=status.state is not ServerState.OFFLINE
            and hook is HookState.INSTALLED
            and status.version != shipped_version(),
            mission=status.mission,
            runs_campaign=host.runs_campaign_mission(),
            run=status.run,
            stuck=status.stuck,
            seconds=status.seconds,
            players=status.players,
            waiting_for=status.waiting_for,
            problem=status.problem,
            can_start=phase in (MissionPhase.FLYING, MissionPhase.OVER),
        )


class SaveFileJs(BaseModel):
    #: With its extension.
    name: str
    modified: datetime

    class Config:
        title = "SaveFile"


class TakeOffProblemsJs(BaseModel):
    """Everything is empty if the mission was made."""

    no_players: bool
    missing_pilots: list[str]
    late_packages: list[str]

    class Config:
        title = "TakeOffProblems"

    @staticmethod
    def of(problems: TakeOffProblems) -> TakeOffProblemsJs:
        return TakeOffProblemsJs(
            no_players=problems.no_players,
            missing_pilots=list(problems.missing_pilots),
            late_packages=list(problems.late_packages),
        )


class LimitsJs(BaseModel):
    min: float
    max: float

    class Config:
        title = "Limits"

    @staticmethod
    def of(limits: tuple[int, int]) -> LimitsJs:
        return LimitsJs(min=limits[0], max=limits[1])


class CloudPresetJs(BaseModel):
    id: str
    name: str
    base: LimitsJs

    class Config:
        title = "CloudPreset"


class WeatherChoiceJs(BaseModel):
    kind: WeatherKind
    preset: str | None = Field(max_length=100)
    base: int
    thickness: int
    density: int
    precipitation: str = Field(max_length=100)

    class Config:
        title = "WeatherChoice"

    def to_choice(self) -> WeatherChoice:
        return WeatherChoice(
            self.kind,
            self.preset,
            self.base,
            self.thickness,
            self.density,
            self.precipitation,
        )


class ConditionsJs(BaseModel):
    #: When the mission starts, in the theater's own time zone.
    start: datetime
    weather: WeatherChoiceJs
    #: Custom clouds work with all of them, presets only with some.
    kinds: list[WeatherKind]
    kinds_with_presets: list[WeatherKind]
    presets: list[CloudPresetJs]
    precipitations: list[str]
    base: LimitsJs
    thickness: LimitsJs
    density: LimitsJs

    class Config:
        title = "Conditions"

    @staticmethod
    def of(game: Game) -> ConditionsJs:
        choice = choice_for(game.conditions.weather)
        return ConditionsJs(
            start=game.conditions.start_time,
            weather=WeatherChoiceJs(
                kind=choice.kind,
                preset=choice.preset,
                base=choice.base,
                thickness=choice.thickness,
                density=choice.density,
                precipitation=choice.precipitation,
            ),
            kinds=list(WeatherKind),
            kinds_with_presets=[k for k in WeatherKind if k in KINDS_WITH_PRESETS],
            presets=[
                CloudPresetJs(
                    id=p.value.name,
                    name=p.value.ui_name,
                    base=LimitsJs(min=p.value.min_base, max=p.value.max_base),
                )
                for p in CLOUD_PRESETS.values()
            ],
            precipitations=list(PRECIPITATIONS),
            base=LimitsJs.of(BASE_LIMITS),
            thickness=LimitsJs.of(THICKNESS_LIMITS),
            density=LimitsJs.of(DENSITY_LIMITS),
        )


class TurnStrengthJs(BaseModel):
    turn: int
    aircraft: int
    vehicles: int
    #: Null if fog of war hides them.
    enemy_aircraft: int | None
    enemy_vehicles: int | None

    class Config:
        title = "TurnStrength"

    @staticmethod
    def all_for(game: Game, viewer: Viewer) -> list[TurnStrengthJs]:
        shown = knows_strength(game, viewer.intel_side)
        turns = []
        for turn, data in enumerate(list(game.game_stats.data_per_turn)):
            own, enemy = data.allied_units, data.enemy_units
            if viewer.side is Player.RED:
                own, enemy = enemy, own
            turns.append(
                TurnStrengthJs(
                    turn=turn,
                    aircraft=own.aircraft_count,
                    vehicles=own.vehicles_count,
                    enemy_aircraft=enemy.aircraft_count if shown else None,
                    enemy_vehicles=enemy.vehicles_count if shown else None,
                )
            )
        return turns


class CreditJs(BaseModel):
    name: str
    reason: str
    url: str | None

    class Config:
        title = "Credit"


class AboutJs(BaseModel):
    app_name: str
    version: str
    history: str
    repository: str
    contributors: list[str]
    credits: list[CreditJs]

    class Config:
        title = "About"


class PreferencesJs(BaseModel):
    saved_game_dir: str = Field(max_length=1000)
    install_dir: str = Field(max_length=1000)
    prefer_liberation_payloads: bool
    setup_on_every_start: bool
    server_port: int = Field(ge=1, le=65535)

    class Config:
        title = "Preferences"
