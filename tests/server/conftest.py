from __future__ import annotations

from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
from starlette.testclient import TestClient

from game import Game, persistency
from game.campaignhost import CampaignHost
from game.commands.command import Command
from game.commands.dispatcher import CommandDispatcher
from game.server import GameContext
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


class FakeInstallation:
    """The preferences, without touching the real ones."""

    def __init__(self) -> None:
        self.preferences: tuple[Any, ...] = ("", "", False, False, 16880)
        self.last_save_file: str | None = None
        self.saves = 0

    def get_saved_game_dir(self) -> str:
        return str(self.preferences[0])

    def get_dcs_install_directory(self) -> str:
        return str(self.preferences[1])

    def prefer_liberation_payloads(self) -> bool:
        return bool(self.preferences[2])

    def setup_preferences_on_every_start(self) -> bool:
        return bool(self.preferences[3])

    def server_port(self) -> int:
        return int(self.preferences[4])

    def setup(
        self,
        saved_game_dir: str,
        install_dir: str,
        prefer_liberation_payloads: bool,
        setup_preferences_on_every_start: bool,
        port: int,
    ) -> None:
        self.preferences = (
            saved_game_dir,
            install_dir,
            prefer_liberation_payloads,
            setup_preferences_on_every_start,
            port,
        )

    def setup_last_save_file(self, last_save_file: str) -> None:
        self.last_save_file = last_save_file

    def save_config(self) -> None:
        self.saves += 1


class FakeOwner(CampaignHost):
    """Stands in for Qt: owns the game on a thread of its own."""

    def __init__(self, game: Game | None) -> None:
        super().__init__(FakeInstallation())
        self.game = game
        self.executor = ThreadPoolExecutor(1)
        self.applied: list[Command] = []
        self.lock_reason: str | None = None

    def post(self, work: Callable[[], None]) -> None:
        self.executor.submit(work)

    def current_time(self) -> datetime:
        return NOW if self.game_loop is None else super().current_time()

    def locked(self) -> str | None:
        return self.lock_reason or super().locked()

    def command_applied(self, command: Command) -> None:
        self.applied.append(command)


@pytest.fixture(scope="session")
def campaign_file(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """A real campaign with a planned turn. Slow to build, so it is made only once."""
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
        path = saved_games / "campaign.retribution"
        game.savepath = str(path)
        assert persistency.save_game(game)
        yield path


@pytest.fixture(scope="module")
def campaign(campaign_file: Path) -> Game:
    """A fresh copy for each file, so that no file depends on what another did."""
    game = persistency.load_game(str(campaign_file))
    assert game is not None
    game.savepath = ""
    game.on_load()
    return game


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
    monkeypatch.setattr(GameContext, "_host", fake, raising=False)
    monkeypatch.setattr(GameContext, "_dispatcher", CommandDispatcher(fake, 10))
    monkeypatch.setattr(QtContext, "_callbacks", MagicMock(), raising=False)
    yield fake
    fake.shut_down()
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
