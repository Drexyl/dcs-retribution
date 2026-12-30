from datetime import datetime
from pathlib import Path

import pytest

from game import persistency
from qt_ui import liberation_install, main


def test_new_game_command_creates_a_campaign(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`new-game` builds its settings by hand, so new required fields can break it."""
    for name in (
        "_dcs_saved_game_folder",
        "_prefer_liberation_payloads",
        "_server_port",
    ):
        monkeypatch.setattr(persistency, name, None, raising=False)
    persistency.setup(str(tmp_path), prefer_liberation_payloads=False, port=0)
    monkeypatch.setattr(liberation_install, "init", lambda: False)
    monkeypatch.setattr(main, "inject_custom_payloads", lambda _path: None)

    game = main.create_game(
        campaign_path=Path("resources/campaigns/black_sea.yaml"),
        blue="USA 2005",
        red="Russia 1990",
        supercarrier=False,
        auto_procurement=False,
        inverted=False,
        cheats=False,
        start_date=datetime(2005, 6, 1),
        restrict_weapons_by_date=False,
        advanced_iads=False,
        use_new_squadron_rules=True,
    )

    assert game.turn == 0
    assert any(s.owned_aircraft for s in game.blue.air_wing.iter_squadrons())
