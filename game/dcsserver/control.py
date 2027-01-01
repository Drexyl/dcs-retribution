from __future__ import annotations

import json
import logging
import os
import re
import shutil
import time
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from threading import RLock
from typing import Any
from uuid import uuid4

from game import persistency
from game.commands.errors import (
    BusyError,
    InvalidCommandError,
    StaleRevisionError,
)

HOOK_FILE = "ReckoningServer.lua"
HOOK_SOURCE = Path("resources/hooks") / HOOK_FILE

#: The hook writes every second. DCS stands still while it loads a mission.
SILENCE_SECONDS = 15.0
SILENCE_WHILE_LOADING_SECONDS = 300.0

#: How long an order may lie there before it is taken back.
ORDER_SECONDS = 20.0

#: If the old mission still runs after this long, no other is going to start.
START_SECONDS = 60.0

#: DCS that is loading is too busy to do anything else. If it has been idle for this
#: long meanwhile, loading has failed.
STUCK_SECONDS = 60


class Action(Enum):
    START = "start"
    STOP = "stop"
    RESTART = "restart"
    PAUSE = "pause"
    RESUME = "resume"


class HookState(Enum):
    MISSING = "missing"
    #: Another version of this app put it there.
    OUTDATED = "outdated"
    INSTALLED = "installed"


class ServerState(Enum):
    #: DCS isn't running, or hasn't loaded the hook.
    OFFLINE = "offline"
    STOPPED = "stopped"
    LOADING = "loading"
    RUNNING = "running"
    PAUSED = "paused"


@dataclass(frozen=True)
class Order:
    id: str
    action: Action
    #: Which mission the server was running, see ServerStatus.run.
    run_before: int
    given_at: float


@dataclass(frozen=True)
class ServerStatus:
    state: ServerState
    #: Changes whenever a mission starts.
    run: int = 0
    mission: str | None = None
    seconds: int = 0
    players: int = 0
    #: The version of the hook that DCS has loaded.
    version: int = 0
    #: Loading has failed, and only stopping the server helps.
    stuck: bool = False
    #: An order that DCS hasn't taken yet.
    waiting_for: Action | None = None
    #: Why the latest order failed.
    problem: str | None = None


def shipped_version() -> int:
    match = re.search(r"^local VERSION = (\d+)", HOOK_SOURCE.read_text("utf-8"), re.M)
    assert match is not None
    return int(match.group(1))


class DcsServer:
    """May be used from any thread."""

    def __init__(self) -> None:
        self._lock = RLock()
        self._beat: str | None = None
        self._beat_at = float("-inf")
        self._order: Order | None = None
        self._problem: str | None = None
        #: Orders that came to nothing.
        self._failed: set[str] = set()
        self._folder_seen: Path | None = None
        #: What the hook wrote most recently.
        self._latest: dict[str, Any] = {}

    # The preferences can change the folder at any time.

    @property
    def hook_path(self) -> Path:
        return persistency.base_path() / "Scripts" / "Hooks" / HOOK_FILE

    def describe_hook_path(self) -> str:
        try:
            return str(self.hook_path)
        except OSError as ex:
            return f"The Saved Games folder can't be reached: {ex}"

    @property
    def _folder(self) -> Path:
        return persistency.base_path() / "Retribution" / "Server"

    def hook_state(self) -> HookState:
        try:
            installed = self.hook_path.read_bytes()
        except OSError:
            return HookState.MISSING
        if installed == HOOK_SOURCE.read_bytes():
            return HookState.INSTALLED
        return HookState.OUTDATED

    def install_hook(self) -> None:
        try:
            path = self.hook_path
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(HOOK_SOURCE, path)
        except OSError as ex:
            logging.exception("Could not install the DCS server hook")
            raise InvalidCommandError(f"{HOOK_FILE} can't be written: {ex}") from ex

    def status(self) -> ServerStatus:
        with self._lock:
            self._follow_folder()
            data = self._read()
            state = self._state_from(data)
            self._follow_order(data)
            waiting_for = None if self._order is None else self._order.action
            if state is ServerState.OFFLINE:
                return ServerStatus(
                    state, waiting_for=waiting_for, problem=self._problem
                )
            return ServerStatus(
                state,
                run=_number(data, "run"),
                mission=str(data["mission"]) if "mission" in data else None,
                seconds=_number(data, "seconds"),
                players=_number(data, "players"),
                version=_number(data, "version"),
                stuck=state is ServerState.LOADING
                and _number(data, "idle") >= STUCK_SECONDS,
                waiting_for=waiting_for,
                problem=self._problem,
            )

    def give(
        self, action: Action, mission: str | None = None, run: int | None = None
    ) -> Order:
        """Returns at once. What comes of it shows in the status.

        run is the one that the user was looking at.
        """
        with self._lock:
            status = self.status()
            if status.state is ServerState.OFFLINE:
                raise InvalidCommandError("The DCS server isn't connected.")
            if run is not None and run != status.run:
                raise StaleRevisionError(
                    "The DCS server has started another mission since you last looked."
                )
            may_free = status.stuck and action is Action.STOP
            if status.state is ServerState.LOADING and not may_free:
                raise BusyError("The DCS server is still loading a mission.")
            if status.waiting_for is not None:
                raise BusyError("The DCS server hasn't followed the last order yet.")
            if status.state is ServerState.STOPPED and action is not Action.START:
                raise InvalidCommandError("No mission is running on the DCS server.")
            order = Order(uuid4().hex, action, status.run, time.monotonic())
            content = {"id": order.id, "action": action.value}
            if mission is not None:
                content["mission"] = mission
            try:
                temporary = self._folder / "command.tmp"
                temporary.write_text(json.dumps(content), encoding="utf-8")
                os.replace(temporary, self._folder / "command.json")
            except OSError as ex:
                logging.exception("Could not write an order for the DCS server")
                raise InvalidCommandError(
                    "The order for the DCS server can't be written."
                ) from ex
            self._order = order
            self._problem = None
            return order

    def has_started(self, order: Order) -> bool | None:
        """Whether a mission started because of this order. None until that is known."""
        with self._lock:
            status = self.status()
            playing = status.state in (ServerState.RUNNING, ServerState.PAUSED)
            if playing and status.run != order.run_before:
                return True
            if order.id in self._failed:
                return False
            if (
                status.state is not ServerState.LOADING
                and time.monotonic() - order.given_at > START_SECONDS
            ):
                self._failed.add(order.id)
                self._problem = "The DCS server didn't start the mission."
                return False
            return None

    def _follow_folder(self) -> None:
        """What one server did says nothing about another."""
        try:
            folder = self._folder
        except OSError:
            # A network share may be gone for a moment.
            return
        if folder == self._folder_seen:
            return
        self._folder_seen = folder
        self._latest = {}
        self._beat = None
        self._beat_at = float("-inf")
        self._problem = None
        if self._order is not None:
            self._failed.add(self._order.id)
            self._order = None

    def _read(self) -> dict[str, Any]:
        try:
            text = (self._folder / "status.json").read_text("utf-8", errors="replace")
            data = json.loads(text)
        except (OSError, ValueError):
            # The hook may just be writing it.
            return self._latest
        if isinstance(data, dict):
            self._latest = data
        return self._latest

    def _state_from(self, data: dict[str, Any]) -> ServerState:
        now = time.monotonic()
        beat = data.get("beat")
        if beat is None:
            return ServerState.OFFLINE
        if beat != self._beat:
            if self._beat is None:
                # It may have been written long before the app started.
                self._beat_at = now - self._age_of_status()
            else:
                self._beat_at = now
            self._beat = beat
        try:
            state = ServerState(data.get("state"))
        except ValueError:
            return ServerState.OFFLINE
        patience = (
            SILENCE_WHILE_LOADING_SECONDS
            if state is ServerState.LOADING
            else SILENCE_SECONDS
        )
        return state if now - self._beat_at <= patience else ServerState.OFFLINE

    def _age_of_status(self) -> float:
        try:
            modified = (self._folder / "status.json").stat().st_mtime
        except OSError:
            return 0.0
        return abs(time.time() - modified)

    def _follow_order(self, data: dict[str, Any]) -> None:
        order, last = self._order, data.get("last")
        if order is None:
            return
        if isinstance(last, dict) and last.get("id") == order.id:
            self._order = None
            if not last.get("ok"):
                self._failed.add(order.id)
                self._problem = str(last.get("problem") or "DCS reported an error.")
        elif time.monotonic() - order.given_at > ORDER_SECONDS:
            self._order = None
            self._failed.add(order.id)
            self._problem = "The DCS server didn't respond."
            try:
                (self._folder / "command.json").unlink(missing_ok=True)
            except OSError:
                logging.exception("Could not take back an order for the DCS server")


def _number(data: dict[str, Any], key: str) -> int:
    value = data.get(key, 0)
    return int(value) if isinstance(value, (int, float)) else 0
