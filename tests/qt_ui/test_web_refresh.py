"""Keeping the Qt models and web clients up to date with each other's changes."""

from __future__ import annotations

import os
from collections import defaultdict
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any, cast

import pytest
from PySide6.QtGui import QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from game.ato import Package
from game.server import EventStream
from game.sim import GameUpdateEvents
from game.theater import Player
from game.timeofday import TimeOfDay
from qt_ui import uiconstants
from qt_ui.models import GameModel
from qt_ui.panelrefresher import SETTLE_MS, PanelRefresher
from qt_ui.simcontroller import SimController
from qt_ui.widgets.conditions.QWeatherWidget import QWeatherWidget
from qt_ui.windows.GameUpdateSignal import GameUpdateSignal
from qt_ui.windows.mission.QPackageDialog import QEditPackageDialog


@pytest.fixture
def model() -> GameModel:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QApplication.instance() or QApplication([])
    GameUpdateSignal()
    return GameModel(None, SimController(None))


@pytest.fixture
def published(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[GameUpdateEvents]]:
    events: list[GameUpdateEvents] = []
    monkeypatch.setattr(EventStream, "put_nowait", events.append)
    yield events


def _package() -> Package:
    return Package(cast(Any, SimpleNamespace(name="target")), cast(Any, None))


def test_removed_packages_close_their_models(model: GameModel) -> None:
    kept, removed = _package(), _package()
    ato = model.ato_model
    ato.ato.packages = [kept, removed]
    kept_model, removed_model = list(ato.packages)
    closed: list[str] = []
    kept_model.deleted.connect(lambda: closed.append("kept"))
    removed_model.deleted.connect(lambda: closed.append("removed"))
    ato.ato.packages = [kept]
    ato.resync()
    assert closed == ["removed"]
    assert list(ato.packages) == [kept_model]


def test_bursts_are_announced_once_and_only_to_the_side_concerned(
    model: GameModel, published: list[GameUpdateEvents]
) -> None:
    refresher = PanelRefresher(model, model.sim_controller)
    model.red_ato_model.resync()
    model.red_ato_model.package_edited.emit()
    assert not published
    QTest.qWait(SETTLE_MS * 3)
    [events] = published
    assert events.ato_changed == {Player.RED}
    assert events.status_changed == set()

    refresher.refresh_status()
    QTest.qWait(SETTLE_MS * 3)
    assert published[1].status_changed == {Player.BLUE, Player.RED}
    assert published[1].ato_changed == set()


def test_the_forecast_can_be_shown_again(
    model: GameModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The conditions dialog relies on it after changing the weather."""
    monkeypatch.setattr(uiconstants, "ICONS", defaultdict(QPixmap))

    widget = QWeatherWidget()
    weather = SimpleNamespace(
        clouds=None,
        fog=None,
        wind=SimpleNamespace(
            **{
                f"at_{level}": SimpleNamespace(speed=5, direction=90)
                for level in ("0m", "2000m", "8000m")
            }
        ),
    )
    widget.conditions = cast(
        Any, SimpleNamespace(weather=weather, time_of_day=TimeOfDay.Day)
    )
    widget.update_forecast()
    assert widget.forecastClouds.text() == "Clear"
    assert widget.windGLSpeedLabel.text() == "9kts"


def test_removing_a_package_closes_the_dialogs_that_add_to_it() -> None:
    closed: list[str] = []

    def dialog(name: str, visible: bool = True) -> Any:
        return SimpleNamespace(
            reject=lambda: closed.append(name), isVisible=lambda: visible
        )

    package = object()
    ato = SimpleNamespace(packages=[package])
    editor = SimpleNamespace(
        package_model=SimpleNamespace(package=package),
        ato_model=SimpleNamespace(ato=ato),
        add_flight_dialog=dialog("add"),
        auto_create_dialog=dialog("auto"),
        isVisible=lambda: True,
        reject=lambda: closed.append("package"),
    )
    QEditPackageDialog.on_deleted(cast(Any, editor))
    assert closed == []
    ato.packages.clear()
    QEditPackageDialog.on_deleted(cast(Any, editor))
    assert closed == ["add", "auto", "package"]

    # Rejecting a finished dialog would take its flight's pilots back twice.
    closed.clear()
    editor.add_flight_dialog = dialog("add", visible=False)
    QEditPackageDialog.on_deleted(cast(Any, editor))
    assert closed == ["auto", "package"]
