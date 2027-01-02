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
from game.commands.errors import InvalidCommandError

#: What Take Off writes, and the only mission that START loads.
MISSION_FILE = "retribution_nextturn.miz"

HOOK_FILE = "ReckoningServer.lua"
HOOK_SOURCE = Path("resources/hooks") / HOOK_FILE

#: The hook writes every second. DCS stands still while it loads a mission.
SILENCE_SECONDS = 15.0
SILENCE_WHILE_LOADING_SECONDS = 300.0

#: How long an order may lie there before it is taken back.
ORDER_SECONDS = 20.0


class Action(Enum):
    START = "start"
    STOP = "stop"
    RESTART = "restart"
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
    given_at: float


@dataclass(frozen=True)
class ServerStatus:
    state: ServerState
    mission: str | None = None
    #: The file of that mission has been written again since it was loaded.
    replaced: bool = False
    seconds: int = 0
    players: int = 0
    #: The version of the hook that DCS has loaded.
    version: int = 0
    #: An order that DCS hasn't taken yet.
    waiting_for: Action | None = None
    #: Why the latest order failed.
    problem: str | None = None

    @property
    def has_our_mission(self) -> bool:
        return self.mission is not None and self.mission.lower() == MISSION_FILE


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
        #: What the hook wrote most recently.
        self._latest: dict[str, Any] = {}

    # The preferences can change the folder at any time.

    @property
    def hook_path(self) -> Path:
        return persistency.base_path() / "Scripts" / "Hooks" / HOOK_FILE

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
                mission=str(data["mission"]) if "mission" in data else None,
                replaced=data.get("replaced") is True,
                seconds=_number(data, "seconds"),
                players=_number(data, "players"),
                version=_number(data, "version"),
                waiting_for=waiting_for,
                problem=self._problem,
            )

    def give(self, action: Action) -> None:
        """Returns at once. What comes of it shows in the status."""
        with self._lock:
            if self.status().state is ServerState.OFFLINE:
                raise InvalidCommandError("The DCS server isn't connected.")
            order = Order(uuid4().hex, action, time.monotonic())
            try:
                temporary = self._folder / "command.tmp"
                temporary.write_text(
                    json.dumps({"id": order.id, "action": action.value}),
                    encoding="utf-8",
                )
                os.replace(temporary, self._folder / "command.json")
            except OSError as ex:
                logging.exception("Could not write an order for the DCS server")
                raise InvalidCommandError(
                    "The order for the DCS server can't be written."
                ) from ex
            self._order = order
            self._problem = None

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
        name = data.get("state")
        try:
            state = ServerState(name)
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
                self._problem = str(last.get("problem") or "DCS reported an error.")
        elif time.monotonic() - order.given_at > ORDER_SECONDS:
            self._order = None
            self._problem = "The DCS server didn't respond."
            try:
                # Or it would be followed much later, when nobody expects it anymore.
                (self._folder / "command.json").unlink(missing_ok=True)
            except OSError:
                logging.exception("Could not take back an order for the DCS server")


def _number(data: dict[str, Any], key: str) -> int:
    value = data.get(key, 0)
    return int(value) if isinstance(value, (int, float)) else 0
