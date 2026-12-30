from __future__ import annotations

from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from starlette.testclient import TestClient

from game import Game, persistency
from game.commands.command import Command
from game.commands.dispatcher import CommandDispatcher
from game.server import EventStream, GameContext
from game.server.app import app
from game.server.auth import AccountId, AuthContext
from game.server.dependencies import QtContext
from game.server.listener import ListenerGuard, ListenerKind
from game.server.network import NetworkManager
from game.server.tls import CertificateManager
from game.sim import GameUpdateEvents
from qt_ui import liberation_install, main

NOW = datetime(2005, 6, 1, 8)
BASE_URL = "http://localhost:16880"


class FakeOwner:
    """Stands in for Qt: owns the game on a thread of its own."""

    def __init__(self, game: Game | None) -> None:
        self.game = game
        self.executor = ThreadPoolExecutor(1)
        self.applied: list[Command] = []
        self.lock_reason: str | None = None

    def post(self, work: Callable[[], None]) -> None:
        self.executor.submit(work)

    def current_game(self) -> Game | None:
        return self.game

    def current_time(self) -> datetime:
        return NOW

    def locked(self) -> str | None:
        return self.lock_reason

    def paused(self) -> nullcontext[None]:
        return nullcontext()

    def publish(self, events: GameUpdateEvents) -> None:
        EventStream.put_nowait(events)

    def command_applied(self, command: Command) -> None:
        self.applied.append(command)


@pytest.fixture(scope="session")
def campaign(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Game]:
    """A real campaign with a planned turn. Slow to build, so tests share it."""
    with pytest.MonkeyPatch.context() as patch:
        for name in (
            "_dcs_saved_game_folder",
            "_prefer_liberation_payloads",
            "_server_port",
        ):
            patch.setattr(persistency, name, None, raising=False)
        saved_games = tmp_path_factory.mktemp("saved_games")
        persistency.setup(str(saved_games), prefer_liberation_payloads=False, port=0)
        patch.setattr(liberation_install, "init", lambda: False)
        patch.setattr(main, "inject_custom_payloads", lambda _path: None)
        game = main.create_game(
            campaign_path=Path("resources/campaigns/black_sea.yaml"),
            blue="USA 2005",
            red="Russia 1990",
            supercarrier=False,
            auto_procurement=True,
            inverted=False,
            cheats=False,
            start_date=NOW,
            restrict_weapons_by_date=False,
            advanced_iads=False,
            use_new_squadron_rules=True,
        )
        game.initialize_turn(GameUpdateEvents())
        yield game


@pytest.fixture
def auth(tmp_path: Path) -> Iterator[AuthContext]:
    context = AuthContext(tmp_path)
    AuthContext.set(context)
    certificates = CertificateManager(tmp_path)
    manager = NetworkManager(tmp_path, app, context.accounts, certificates, 16880)
    NetworkManager.set(manager)
    yield context
    manager.stop()
    NetworkManager.set(None)
    AuthContext.set(None)


@pytest.fixture
def owner(
    campaign: Game, auth: AuthContext, monkeypatch: pytest.MonkeyPatch
) -> Iterator[FakeOwner]:
    fake = FakeOwner(campaign)
    monkeypatch.setattr(GameContext, "_game_model", fake, raising=False)
    monkeypatch.setattr(GameContext, "_dispatcher", CommandDispatcher(fake, 10))
    monkeypatch.setattr(QtContext, "_callbacks", MagicMock(), raising=False)
    yield fake
    fake.executor.shutdown()


class Browsers:
    def __init__(self, auth: AuthContext) -> None:
        self.auth = auth
        self.guard = ListenerGuard(app, ListenerKind.DESKTOP)

    def anonymous(self) -> TestClient:
        return TestClient(self.guard, BASE_URL, client=("127.0.0.1", 50000))

    def signed_in(self, account: AccountId, desktop: bool = False) -> TestClient:
        client = self.anonymous()
        token, _ = self.auth.sessions.create(account, desktop)
        client.cookies.set("reckoning_session", token)
        return client


@pytest.fixture
def browsers(owner: FakeOwner, auth: AuthContext) -> Browsers:
    return Browsers(auth)
