"""Owns the open campaign and moves it along."""

from __future__ import annotations

import logging
import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, TYPE_CHECKING

from game import naming, persistency
from game.ato.flightstate import Uninitialized
from game.commands.errors import (
    BusyError,
    CommandError,
    InvalidCommandError,
    NotFoundError,
    StaleRevisionError,
)
from game.dcsserver import DcsServer, MISSION_FILE
from game.debrieflog import DebriefLogThread, MissionRecord, MissionRoster
from game.debriefingreport import MissionReport, report_on
from game.layout import LAYOUTS
from game.livemission import LiveDataThread, LivePicture, LiveTracker
from game.migrator import Migrator
from game.polldebriefingfilethread import PollDebriefingFileThread
from game.profiling import logged_duration
from game.settings.editing import SettingError
from game.settings.settings import FastForwardStopCondition
from game.sim.gameloop import GameLoop
from game.sim.gameupdatecallbacks import GameUpdateCallbacks
from game.sim.gameupdateevents import GameUpdateEvents
from game.sim.simspeedsetting import SimSpeedSetting
from game.squadrons.airwingplan import AirWingPlanError
from game.theater.controlpoint import motorpools_inside_capture_zone
from game.theater.player import Player
from game.weather.editing import WeatherChoice, WeatherError, make_weather
from .installation import Installation
from .mission import (
    LateStarts,
    MissionPhase,
    MissionProgress,
    TakeOffProblems,
    describe,
    fix_start_times,
    flights_missing_pilots,
    late_packages,
)
from .newgame import NewGameDraft, NewGameError, load_campaigns

if TYPE_CHECKING:
    from game import Game
    from game.commands.command import Command
    from game.debriefing import Debriefing
    from game.game import TurnState

BOTH_SIDES = frozenset({Player.BLUE, Player.RED})

PRETENSE_FILE = "pretense_campaign.miz"

#: How long to look for DCS's own log after the results were accepted.
LATE_LOG_SECONDS = 300.0

#: While the simulation runs, the clock and flights change many times a second.
PANEL_INTERVAL_SECONDS = 1.0


class CampaignHost(ABC):
    """What the app is doing, whichever windows and browsers are showing it.

    Everything that changes something must be called on the owning thread, which `post`
    does. The attributes can be read from any thread.
    """

    def __init__(self, installation: Installation) -> None:
        self.installation = installation
        self.game: Game | None = None
        self.game_loop: GameLoop | None = None
        self.mission = MissionProgress()
        #: The latest accepted results, until another campaign is opened.
        self.last_report: MissionReport | None = None
        #: How the campaign that was just open ended.
        self.ending: TurnState | None = None
        self.draft: NewGameDraft | None = None
        self.dcs_server = DcsServer()
        #: Something the admin should know about the campaign that was opened.
        self.notice: str | None = None
        #: Whether to offer running the simulation by hand.
        self.show_sim_speed = False
        self._debriefing: Debriefing | None = None
        self._poller: PollDebriefingFileThread | None = None
        #: The latest from the mission being flown, once DCS has sent something.
        self.live: LiveTracker | None = None
        self._live_thread: LiveDataThread | None = None
        #: What DCS's own log tells about the mission of `last_report`, if it was found.
        self.last_record: MissionRecord | None = None
        #: The same for a mission whose results haven't been accepted yet.
        self._record: MissionRecord | None = None
        self._log_thread: DebriefLogThread | None = None
        self._panels_announced = 0.0
        #: The names used by the open campaign, while a generated draft uses its own.
        self._used_names: dict[str, Any] | None = None

    # What the command dispatcher needs.

    @abstractmethod
    def post(self, work: Callable[[], None]) -> None:
        """Queues work on the owning thread and returns immediately."""

    def current_game(self) -> Game | None:
        return self.game

    def current_time(self) -> datetime:
        if self.game_loop is None:
            raise RuntimeError("No game is loaded")
        return self.game_loop.current_time_in_sim

    def locked(self) -> str | None:
        if self.mission.in_progress:
            return "The mission is being flown, so the plan can't be changed now."
        if self.draft is not None and self.draft.game is not None:
            return "A new campaign is being set up, so this one can't be changed now."
        return None

    def paused(self) -> AbstractContextManager[None]:
        return nullcontext() if self.game_loop is None else self.game_loop.paused_sim()

    def publish(self, events: GameUpdateEvents) -> None:
        from game.server.eventstream import EventStream

        EventStream.put_nowait(events)

    def command_applied(self, command: Command) -> None:
        """Nothing here keeps copies of the campaign that would need refreshing."""

    # Opening and saving.

    def campaign_changed(self) -> None:
        """Called after another campaign was opened, or the open one was renamed."""

    def announce_panels(self) -> None:
        """Has everyone fetch the packages and status cards again."""
        self.publish(
            GameUpdateEvents(
                ato_changed=set(BOTH_SIDES), status_changed=set(BOTH_SIDES)
            )
        )

    def use_game(self, game: Game | None) -> None:
        """Replaces the open campaign. None closes it."""
        from game.server.eventstream import EventStream

        self._stop_waiting()
        self._stop_reading_log()
        self._start_loop(game)
        self._used_names = None
        self.game = game
        self.mission = MissionProgress()
        self.last_report = None
        self.last_record = None
        self.ending = None
        self.notice = None if game is None else motorpool_warning(game)
        EventStream.drain()
        self.publish(GameUpdateEvents().game_loaded(game))
        self.campaign_changed()

    def shut_down(self) -> None:
        """Stops the threads that would keep the app running."""
        self._stop_waiting()
        self._stop_reading_log()
        if self.game_loop is not None:
            self.game_loop.pause()

    def _start_loop(self, game: Game | None) -> None:
        if self.game_loop is not None:
            self.game_loop.pause()
        self.game_loop = (
            None
            if game is None
            else GameLoop(game, GameUpdateCallbacks(lambda: None, self._on_sim_update))
        )

    def _on_sim_update(self, events: GameUpdateEvents) -> None:
        """May be called on the simulation's own thread."""
        now = time.monotonic()
        ended = events.simulation_complete
        if ended or now - self._panels_announced >= PANEL_INTERVAL_SECONDS:
            self._panels_announced = now
            events.ato_changed |= BOTH_SIDES
            events.status_changed |= BOTH_SIDES
        self.publish(events)

    def open_file(self, path: Path) -> None:
        self._require_no_mission()
        if self.draft is not None:
            # This restores what the open campaign needs, so not after loading another.
            self.reopen_draft()
        game = persistency.load_game(str(path))
        try:
            if game is None:
                raise RuntimeError("The save could not be read")
            Migrator(game, path.suffix == ".liberation")
        except Exception as ex:
            logging.exception("Could not open %s", path)
            if self.game is not None:
                # Reading the save replaced things that all campaigns share.
                self.game.on_load()
            raise InvalidCommandError(
                f"{path.name} isn't compatible with this version. Please report the "
                "issue on GitHub or Discord, and include the file."
            ) from ex
        self.discard_draft()
        self.use_game(game)

    def save(self, path: Path | None = None) -> None:
        """Saves to a new file, or to the one that the campaign came from."""
        game = self._require_unlocked()
        before = game.savepath
        if path is not None:
            game.savepath = str(path)
        if not game.savepath:
            raise InvalidCommandError("Choose a name for the save first.")
        if not persistency.save_game(game):
            game.savepath = before
            raise InvalidCommandError("The campaign could not be saved. See the logs.")
        self.installation.setup_last_save_file(game.savepath)
        self.installation.save_config()
        self.campaign_changed()

    def _require_game(self, turn: int | None = None) -> Game:
        if self.game is None:
            raise NotFoundError("No campaign is loaded.")
        if turn is not None and turn != self.game.turn:
            raise StaleRevisionError("A new turn has started since you last looked.")
        return self.game

    def _require_unlocked(self, turn: int | None = None) -> Game:
        game = self._require_game(turn)
        if (reason := self.locked()) is not None:
            raise BusyError(reason)
        return game

    def _require_no_mission(self) -> None:
        if self.mission.in_progress:
            raise BusyError("Finish or give up the mission being flown first.")

    # Turns.

    def set_speed(self, speed: SimSpeedSetting) -> None:
        game, loop = self._require_unlocked(), self.game_loop
        assert loop is not None
        if game.turn == 0:
            raise InvalidCommandError("Begin the campaign first.")
        if loop.completed and speed is not SimSpeedSetting.PAUSED:
            raise InvalidCommandError("The simulation has already finished.")
        loop.set_simulation_speed(speed)
        self.announce_panels()

    def change_conditions(
        self, turn: int, start: datetime, choice: WeatherChoice
    ) -> None:
        """Changes the weather, and plans the turn again if it starts at another time."""
        game = self._require_unlocked(turn)
        # Several turns make up a day, and the date is the campaign's first.
        try:
            first_day = start.date() - timedelta(days=game.turn // 4)
            weather = make_weather(
                choice,
                game.theater.seasonal_conditions,
                start.date(),
                game.current_turn_time_of_day,
            )
        except OverflowError as ex:
            raise InvalidCommandError("That date is too early.") from ex
        except WeatherError as ex:
            raise InvalidCommandError(str(ex)) from ex
        with self.paused():
            is_new_time = start != game.conditions.start_time
            game.conditions.weather = weather
            if is_new_time:
                game.date = first_day
                game.conditions.start_time = start
                events = GameUpdateEvents()
                if game.turn > 0:
                    game.initialize_turn(events)
                self.publish(events)
        if is_new_time:
            self._start_loop(game)
        self.announce_panels()

    def pass_turn(self, turn: int) -> None:
        game = self._require_unlocked(turn)
        with logged_duration("Skipping turn"):
            game.pass_turn(no_action=True)
        self._turn_ended(game)

    def _turn_ended(self, game: Game) -> None:
        from game.game import TurnState

        state = game.check_win_loss()
        if state is TurnState.CONTINUE:
            self._start_loop(game)
            self.announce_panels()
            return
        report, record = self.last_report, self.last_record
        # The log of the last mission may still be on its way.
        log_thread, self._log_thread = self._log_thread, None
        self.use_game(None)
        self.last_report, self.last_record = report, record
        self._log_thread = log_thread
        self.ending = state
        self.announce_panels()

    def take_off(
        self, turn: int, without_players: bool, late_starts: LateStarts | None
    ) -> TakeOffProblems:
        """Writes the mission and waits for its results.

        Returns the problems that need an answer first, if there are any.
        """
        game, loop = self._require_unlocked(turn), self.game_loop
        assert loop is not None
        if game.turn == 0:
            raise InvalidCommandError("Begin the campaign first.")
        if not all(c.is_ready for c in game.coalitions):
            raise InvalidCommandError("Mark both sides as ready first.")
        now = loop.current_time_in_sim
        late = late_packages(game, now)
        problems = TakeOffProblems(
            no_players=not without_players and not game.ato_has_clients(),
            missing_pilots=tuple(flights_missing_pilots(game)),
            late_packages=(
                tuple(describe(p) for p in late) if late_starts is None else ()
            ),
        )
        if problems:
            return problems
        self._set_phase(MissionPhase.PREPARING)
        try:
            if late_starts is LateStarts.FIX:
                fix_start_times(late, now)
            if game.settings.fast_forward_stop_condition not in (
                FastForwardStopCondition.DISABLED,
                FastForwardStopCondition.MANUAL,
            ):
                with logged_duration("Simulating to first contact"):
                    loop.run_to_first_contact()
            loop.pause_and_generate_miz(persistency.mission_path_for(MISSION_FILE))
        except Exception:
            self._reset_mission(game)
            raise
        self._debriefing = None
        self._set_phase(MissionPhase.FLYING)
        self._wait_for_results(loop)
        return problems

    def _set_phase(
        self, phase: MissionPhase, results: MissionReport | None = None
    ) -> None:
        self.mission = MissionProgress(phase, results)
        self.announce_panels()

    def _wait_for_results(self, loop: GameLoop) -> None:
        def on_results(debriefing: Debriefing) -> None:
            self.post(lambda: self._receive_results(poller, debriefing))

        poller = PollDebriefingFileThread(on_results, loop.sim)
        self._poller = poller
        poller.start()
        self._follow_mission(loop)
        self._read_log(loop)

    def _follow_mission(self, loop: GameLoop) -> None:
        assert loop.sim.unit_map is not None
        tracker = LiveTracker(loop.sim.unit_map)

        def on_picture(picture: LivePicture) -> None:
            """Called on the thread that reads the file."""
            tracker.update(picture)
            if self.live is tracker:
                self.publish(GameUpdateEvents(live_changed=True))

        def on_silence() -> None:
            tracker.silent = True
            if self.live is tracker:
                self.publish(GameUpdateEvents(live_changed=True))

        self.live = tracker
        self._live_thread = LiveDataThread(
            on_picture,
            on_silence,
            loop.sim.unit_map.mission_id,
            loop.sim.miz_generated_at,
        )
        self._live_thread.start()

    def _read_log(self, loop: GameLoop) -> None:
        self._stop_reading_log()
        try:
            self._start_reading_log(loop)
        except Exception:
            # The mission can be flown without it.
            logging.exception("Can't look for DCS's debrief.log")

    def _start_reading_log(self, loop: GameLoop) -> None:
        unit_map = loop.sim.unit_map
        assert unit_map is not None

        def on_record(record: MissionRecord) -> None:
            """Called on the thread that reads the file."""
            self.post(lambda: self._receive_record(thread, record))

        thread = DebriefLogThread(
            on_record,
            MissionRoster.of(unit_map, loop.sim.time),
            persistency.mission_path_for(MISSION_FILE).stat().st_mtime,
        )
        self._log_thread = thread
        thread.start()

    def _receive_record(self, thread: DebriefLogThread, record: MissionRecord) -> None:
        if thread is not self._log_thread:
            # It belongs to a mission that was given up in the meantime.
            return
        if self.mission.in_progress:
            self._record = record
            return
        # The results were accepted before DCS wrote this.
        self.last_record = record
        self._stop_reading_log()
        self.announce_panels()

    def _stop_reading_log(self) -> None:
        if self._log_thread is not None:
            self._log_thread.stop()
        self._log_thread = None
        self._record = None

    def _stop_waiting(self) -> None:
        if self._poller is not None:
            self._poller.stop()
        self._poller = None
        if self._live_thread is not None:
            self._live_thread.stop()
        self._live_thread = None
        if self.live is not None:
            self.live = None
            self.publish(GameUpdateEvents(live_changed=True))
        self._debriefing = None

    def _receive_results(
        self, poller: PollDebriefingFileThread | None, debriefing: Debriefing
    ) -> None:
        if poller is not self._poller or self.game is None:
            # They belong to a mission that was given up in the meantime.
            return
        if self.mission.phase not in (MissionPhase.FLYING, MissionPhase.OVER):
            return
        self._debriefing = debriefing
        ended = debriefing.state_data.mission_ended
        if not ended and self.mission.phase is MissionPhase.OVER:
            # It is being flown once more, so the log is of the time before.
            self._record = None
        self._set_phase(
            MissionPhase.OVER if ended else MissionPhase.FLYING,
            report_on(debriefing, self.game.turn, detailed=False),
        )

    def _require_waiting(self) -> tuple[Game, GameLoop]:
        game, loop = self._require_game(), self.game_loop
        if loop is None or self.mission.phase not in (
            MissionPhase.FLYING,
            MissionPhase.OVER,
        ):
            raise InvalidCommandError("No mission is being flown.")
        return game, loop

    def submit_results(self, state: dict[str, Any]) -> None:
        """Uses the contents of a state.json chosen by hand."""
        _, loop = self._require_waiting()
        try:
            debriefing = loop.sim.debrief({**state, "mission_ended": True})
        except Exception as ex:
            logging.exception("Could not read the submitted results")
            raise InvalidCommandError(
                "That file doesn't hold the results of this mission."
            ) from ex
        self._stop_waiting()
        self._receive_results(None, debriefing)

    def accept_results(self, turn: int) -> None:
        self._require_game(turn)
        game, loop = self._require_waiting()
        debriefing = self._debriefing
        if debriefing is None or self.mission.phase is not MissionPhase.OVER:
            raise InvalidCommandError("The mission hasn't ended yet.")
        self._stop_waiting()
        self._set_phase(MissionPhase.PROCESSING, self.mission.results)
        try:
            with logged_duration("Turn processing"):
                loop.complete_with_results(debriefing)
                game.pass_turn()
            # Pilots are also captured while the turn ends.
            self.last_report = report_on(debriefing, turn, detailed=True)
            self.last_record = self._record
            if self.last_record is not None:
                # A server may fly the mission once more, which isn't what was accepted.
                self._stop_reading_log()
            elif self._log_thread is not None:
                self._log_thread.stop_after(LATE_LOG_SECONDS)
        except Exception:
            # What comes now would be taken for the log of the previous mission.
            self._stop_reading_log()
            raise
        finally:
            self.mission = MissionProgress()
            self.announce_panels()
        self._turn_ended(game)

    def abort_mission(self) -> None:
        game, _ = self._require_waiting()
        self._reset_mission(game)

    def _reset_mission(self, game: Game) -> None:
        self._stop_waiting()
        self._stop_reading_log()
        self._start_loop(game)
        events = GameUpdateEvents()
        for flight in game.db.flights.objects.values():
            flight.state = Uninitialized(flight, game.settings)
            events.update_flight(flight)
        for control_point in game.theater.controlpoints:
            control_point.release_parking_slots()
        self.mission = MissionProgress()
        self.publish(events)
        self.announce_panels()

    # Setting up another campaign.

    def start_draft(self) -> None:
        self._require_no_mission()
        self.discard_draft()
        try:
            self.draft = NewGameDraft(load_campaigns())
        except (NewGameError, SettingError) as ex:
            raise InvalidCommandError(str(ex)) from ex
        self.announce_panels()

    def generate_draft(self) -> None:
        """Slow, and locks the open campaign until the draft is used or discarded."""
        self._require_no_mission()
        draft = self.require_draft()
        self.reopen_draft()
        if self.game_loop is not None:
            self.game_loop.pause()
        self._used_names = naming.namegen.state()
        try:
            draft.generate()
        except Exception as ex:
            logging.exception("Could not generate the campaign")
            self._restore_shared_state()
            raise InvalidCommandError(
                f"The campaign could not be generated: {ex}"
            ) from ex
        self.announce_panels()

    def require_draft(self) -> NewGameDraft:
        if self.draft is None:
            raise InvalidCommandError("No new campaign is being set up.")
        return self.draft

    def _restore_shared_state(self) -> None:
        """Generating a campaign takes over things that all campaigns share."""
        if self._used_names is not None:
            naming.namegen.restore(self._used_names)
            self._used_names = None
        if self.game is not None:
            self.game.on_load()

    def reopen_draft(self) -> None:
        """Goes back to the choices from before the campaign was generated."""
        draft = self.require_draft()
        if draft.game is not None:
            draft.game = None
            self._restore_shared_state()
            self.announce_panels()

    def discard_draft(self) -> None:
        if self.draft is not None:
            self.reopen_draft()
            self.draft = None
            self.announce_panels()

    def begin_draft(self, configure: Callable[[Game], None]) -> None:
        """Opens the generated campaign in place of the current one."""
        self._require_no_mission()
        draft = self.require_draft()
        try:
            game = draft.finish(configure)
        except (AirWingPlanError, NewGameError) as ex:
            raise InvalidCommandError(str(ex)) from ex
        except CommandError:
            raise
        except Exception as ex:
            logging.exception("Could not begin the campaign")
            # It was changed halfway, so it has to be generated again.
            self.reopen_draft()
            raise InvalidCommandError(f"The campaign could not begin: {ex}") from ex
        self.draft = None
        self.use_game(game)

    # Everything else.

    def import_layouts(self) -> None:
        LAYOUTS.import_templates()

    def generate_pretense(self) -> Path:
        from game.pretense.pretensemissiongenerator import PretenseMissionGenerator

        game = self._require_unlocked()
        output = persistency.mission_path_for(PRETENSE_FILE)
        generator = PretenseMissionGenerator(game, game.conditions.start_time)
        try:
            generator.generate_miz(output)
        except Exception:
            backups = persistency.pre_pretense_backups_dir()
            latest = backups / ".pre-pretense-backup.retribution"
            if latest.exists():
                stamp = datetime.now().strftime("%Y-%m-%dT%H_%M_%S")
                copy = backups / f"pre-pretense-backup_{stamp}.retribution"
                copy.write_bytes(latest.read_bytes())
            raise
        # Generating it changes the campaign, so it goes on from a copy made before.
        self.use_game(generator.game)
        return output


def motorpool_warning(game: Game) -> str | None:
    if not game.settings.motorpool_enabled:
        return None
    violations = motorpools_inside_capture_zone(game.theater.controlpoints)
    if not violations:
        return None
    return (
        "These motorpools are inside their control point's 3 km capture zone, so their "
        "parked reserve vehicles will block base capture. Move each Garage_A marker "
        "outside the capture radius:\n" + "\n".join(str(v) for v in violations)
    )
