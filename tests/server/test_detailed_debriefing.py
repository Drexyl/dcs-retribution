"""What each side is told from DCS's own log of a mission."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any
from uuid import UUID, uuid4

import pytest

from game import Game
from game.debrieflog import DebriefLog, MissionRecord, MissionRoster, RosterEntry
from game.debriefingreport import MissionReport
from game.intel.report import IntelLevel, IntelSource
from game.server.auth import AccountId, Viewer
from game.server.host.details import DetailedDebriefingJs
from game.settings.fog import FogOfWar
from game.theater import Player, TheaterGroundObject
from game.viewer import VIEWERS, AdminPicture
from .conftest import Browsers, FakeOwner
from .test_campaign_host import ok
from .test_debrief_log import (
    AIR,
    BLUE,
    GROUND,
    RED,
    SHIP,
    STRUCTURE,
    WEAPON,
    deed,
    log_text,
    unit,
)

OUR_FLIGHT, THEIR_FLIGHT = uuid4(), uuid4()


def victim(party: dict[str, Any]) -> dict[str, Any]:
    return {k.replace("initiator", "target"): v for k, v in party.items()}


VIPER = unit("initiator", 101, 1, "F-16C_50", BLUE, AIR) | {
    "initiatorPilotName": "Jane"
}
WINGMAN = unit("initiator", 102, 2, "F-16C_50", BLUE, AIR)
TANK = unit("initiator", 103, 3, "M-1 Abrams", BLUE, GROUND)
MIG = unit("initiator", 201, 11, "MiG-29S", RED, AIR) | {"initiatorPilotName": "Ivan"}
SAM = unit("initiator", 202, 12, "S-300PS 5P85C ln", RED, GROUND)
RADAR = unit("initiator", 203, 13, "S-300PS 40B6M tr", RED, GROUND)
T90 = unit("initiator", 204, 14, "T-90", RED, GROUND)
TRUCK = unit("initiator", 205, 15, "Ural-375", RED, GROUND)
STRANGER = unit("initiator", 206, 1_000_001, "Soldier RPG", RED, GROUND)


@pytest.fixture
def foggy(campaign: Game) -> Iterator[Game]:
    before = campaign.settings.fog_of_war
    campaign.settings.fog_of_war = FogOfWar.FULL
    yield campaign
    campaign.settings.fog_of_war = before


@pytest.fixture
def site(foggy: Game) -> Iterator[TheaterGroundObject]:
    """A site of Red's that Blue doesn't know of."""
    found = next(
        tgo
        for cp in foggy.theater.controlpoints
        if cp.captured.is_red
        for tgo in cp.ground_objects
        if tgo.has_live_radar_sam
    )
    before = foggy.blue.intel.sites.pop(found.id, None)
    yield found
    foggy.blue.intel.sites.pop(found.id, None)
    if before is not None:
        foggy.blue.intel.sites[found.id] = before


def roster(site_id: UUID) -> MissionRoster:
    def flying(name: str, kind: str, side: Player, flight: UUID) -> RosterEntry:
        return RosterEntry(
            name,
            kind,
            side,
            f"{kind} by name",
            f"Flight of {name}",
            flight,
            "BARCAP",
            f"Target of {name}",
            f"Squadron of {name}",
            f"Pilot of {name}",
        )

    red = Player.RED
    return MissionRoster(
        51515,
        {
            1: flying("viper", "F-16C_50", Player.BLUE, OUR_FLIGHT),
            2: flying("wingman", "F-16C_50", Player.BLUE, OUR_FLIGHT),
            3: RosterEntry(
                "tank",
                "M-1 Abrams",
                Player.BLUE,
                "M1A2",
                "Our army",
                at_front_line=True,
            ),
            11: flying("mig", "MiG-29S", red, THEIR_FLIGHT),
            12: RosterEntry(
                "l", "S-300PS 5P85C ln", red, "SA-10 TEL", "SECRET", site_id=site_id
            ),
            13: RosterEntry(
                "r", "S-300PS 40B6M tr", red, "SA-10 TR", "SECRET", site_id=site_id
            ),
            14: RosterEntry("t", "T-90", red, "T-90A", "SECRET", at_front_line=True),
            15: RosterEntry("u", "Ural-375", red, "Ural truck", "SECRET"),
        },
    )


def event(kind: str, time: float, who: dict[str, Any], **more: Any) -> dict[str, Any]:
    return {"type": kind, "t": time} | who | more


EVENTS = [
    event("takeoff", 1, VIPER, place="Hama"),
    event("takeoff", 2, MIG, place="SECRET BASE"),
    # We destroy a fighter.
    deed("shot", 10, 10) | VIPER | victim(MIG),
    deed("hit", 11, 20, cause=10) | VIPER | victim(MIG),
    deed("kill", 12, 20, cause=11) | VIPER | victim(MIG),
    # A missile misses us, and another one hits.
    deed("shot", 20, 30) | SAM | victim(VIPER) | {"weapon": "5V55"},
    deed("shot", 21, 31) | SAM | victim(WINGMAN) | {"weapon": "5V55"},
    deed("hit", 22, 40, cause=21) | SAM | victim(WINGMAN) | {"weapon": "5V55"},
    deed("kill", 23, 40, cause=22) | SAM | victim(WINGMAN) | {"weapon": "5V55"},
    # We hit its site, and see the radar burn.
    deed("shot", 30, 50) | VIPER | {"weapon": "GBU-31"},
    deed("hit", 31, 60, cause=30) | VIPER | victim(RADAR) | {"weapon": "GBU-31"},
    deed("kill", 32, 60, cause=31) | VIPER | victim(RADAR) | {"weapon": "GBU-31"},
    # Things that only Red knows of.
    event("dead", 70, TRUCK),
    deed("hit", 41, 71) | STRANGER | victim(TRUCK) | {"weapon": "SECRET RPG"},
    event("eject", 72, MIG),
    # Everyone can see the front line.
    deed("hit", 50, 80) | STRANGER | victim(T90) | {"weapon": "SECRET RPG"},
    event("dead", 81, T90),
    event("base captured", 90, T90, place="Hatay"),
]


@pytest.fixture
def record(site: TheaterGroundObject) -> MissionRecord:
    return MissionRecord(DebriefLog.from_text(log_text(EVENTS)), roster(site.id))


def told(
    record: MissionRecord, game: Game | None, viewer: Viewer
) -> tuple[DetailedDebriefingJs, str]:
    data = DetailedDebriefingJs.for_viewer(record, 4, game, viewer)
    return data, data.model_dump_json()


BLUE_GENERAL = VIEWERS[AccountId.BLUE_GENERAL]
RED_GENERAL = VIEWERS[AccountId.RED_GENERAL]


def test_fog_hides_what_we_cannot_know(foggy: Game, record: MissionRecord) -> None:
    data, text = told(record, foggy, BLUE_GENERAL)
    assert not data.complete and data.side is Player.BLUE
    assert (data.turn, data.start_clock, data.duration) == (4, 51515, 600)
    for hidden in (
        "SECRET",
        "5V55",
        "SA-10",
        "S-300",
        "Ural",
        "Soldier",
        "Ivan",
        "of mig",
        str(THEIR_FLIGHT),
        "1000001",
    ):
        assert hidden not in text, hidden
    viper, *_ = [p for p in data.parties if p.player == "Jane"]
    assert viper.pilot == "Pilot of viper" and viper.squadron == "Squadron of viper"
    assert viper.flight_id == OUR_FLIGHT and viper.type == "F-16C_50 by name"

    ours, theirs, bomb = data.attacks
    assert ours.target is not None
    mig = data.parties[ours.target]
    assert mig.type == "MiG-29S by name" and mig.pilot is None and mig.group is None
    assert ours.at_air and ours.struck[0].destroyed
    # The one that missed isn't told, nor when the other one was fired.
    assert (theirs.time, theirs.shots, theirs.weapon) == (40, 0, None)
    assert theirs.actor is not None
    launcher = data.parties[theirs.actor]
    assert (launcher.type, launcher.kind, launcher.side) == (None, "ground", Player.RED)
    # We see it burn, but not what it was.
    radar = data.parties[bomb.struck[0].target]
    assert bomb.struck[0].destroyed and radar.type is None

    victims = [
        (data.parties[l.victim].type, l.was_hit, l.confirmed) for l in data.losses
    ]
    assert victims == [
        ("MiG-29S by name", True, True),
        ("F-16C_50 by name", True, True),
        (None, True, True),
        # Who destroyed it isn't told.
        ("T-90A", False, False),
    ]
    assert [(i.kind, i.place) for i in data.incidents] == [
        ("takeoff", "Hama"),
        ("capture", "Hatay"),
    ]


def test_what_intelligence_has_identified(
    foggy: Game, site: TheaterGroundObject, record: MissionRecord
) -> None:
    def observe(level: IntelLevel) -> str:
        foggy.blue.intel.observe(
            site, level, IntelSource.PHOTO, foggy.turn, foggy.settings
        )
        return told(record, foggy, BLUE_GENERAL)[1]

    assert "SA-10" not in observe(IntelLevel.LOCATED)
    text = observe(IntelLevel.IDENTIFIED)
    assert "SA-10 TEL" in text and "SA-10 TR" in text and "5V55" in text
    assert "SECRET" not in text


def test_the_other_side(foggy: Game, record: MissionRecord) -> None:
    data, text = told(record, foggy, RED_GENERAL)
    assert data.side is Player.RED
    assert "Ivan" in text and "5V55" in text and "SECRET BASE" in text
    for hidden in ("Jane", "of viper", "of wingman", "Hama", str(OUR_FLIGHT)):
        assert hidden not in text
    # Both missiles are their own.
    assert sum(a.shots for a in data.attacks) == 2


def test_everything_is_told_without_fog(foggy: Game, record: MissionRecord) -> None:
    foggy.settings.fog_of_war = FogOfWar.OFF
    data, text = told(record, foggy, BLUE_GENERAL)
    assert data.complete
    assert len(data.attacks) == len(record.attacks)
    assert len(data.losses) == len(record.losses) == 5
    assert "5V55" in text and "Ural truck" in text
    # The enemy's orders are still its own.
    for hidden in ("Ivan", "of mig", str(THEIR_FLIGHT)):
        assert hidden not in text


def test_everything_is_told_after_the_campaign(record: MissionRecord) -> None:
    data, text = told(record, None, BLUE_GENERAL)
    assert data.complete
    assert "Ivan" in text and "Pilot of mig" in text and "Jane" in text


def test_the_admin_has_the_chosen_picture(
    foggy: Game, record: MissionRecord, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = VIEWERS[AccountId.ADMIN]
    assert told(record, foggy, admin)[1] == told(record, foggy, BLUE_GENERAL)[1]
    monkeypatch.setattr(AdminPicture, "side", None)
    text = told(record, foggy, admin)[1]
    assert "Ivan" in text and "SECRET" in text and "Jane" in text


def attacks_of(events: list[dict[str, Any]]) -> list[tuple[Any, ...]]:
    log = DebriefLog.from_text(log_text(events))
    return [
        (
            a.weapon,
            a.at_air,
            a.shots,
            a.rounds,
            [(s.target.type_id, s.hits, s.destroyed) for s in a.struck],
        )
        for a in MissionRecord(log, MissionRoster(0, {})).attacks
    ]


def test_gunfire_and_its_hits() -> None:
    gun, rounds = {"weapon": "M-61"}, {"weapon": "20mm HE"}
    assert attacks_of(
        [
            deed("start shooting", 2, 10) | VIPER | gun,
            deed("end shooting", 3, 12) | VIPER | gun | {"ammo_consumption": 90},
            deed("hit", 4, 12.5) | VIPER | victim(MIG) | rounds,
            deed("hit", 5, 12.6) | VIPER | victim(MIG) | rounds,
            deed("kill", 6, 13, cause=5) | VIPER | victim(MIG) | rounds,
            # Long after that burst, and by somebody who didn't fire one.
            deed("hit", 7, 200) | VIPER | victim(T90) | rounds,
            deed("kill", 8, 201) | VIPER | victim(T90) | rounds,
            deed("hit", 9, 202) | TANK | victim(T90) | rounds,
        ]
    ) == [
        ("M-61", True, 0, 90, [("MiG-29S", 2, True)]),
        ("20mm HE", False, 0, 0, [("T-90", 1, True)]),
        ("20mm HE", False, 0, 0, [("T-90", 1, False)]),
    ]


def test_hits_without_a_link_to_their_shot() -> None:
    bomb, gun = {"weapon": "Mk-82"}, {"weapon": "M-61"}
    assert attacks_of(
        [
            deed("shot", 2, 5) | VIPER | bomb,
            deed("shot", 3, 6) | VIPER | bomb,
            deed("start shooting", 4, 10) | VIPER | gun,
            deed("hit", 5, 30) | VIPER | victim(T90) | bomb,
            deed("hit", 6, 30) | VIPER | victim(T90) | bomb,
            deed("hit", 7, 31) | VIPER | victim(TRUCK) | bomb,
            deed("kill", 8, 31) | VIPER | victim(T90) | bomb,
            # Too late to be one of them, and not of the gun either.
            deed("hit", 9, 900) | VIPER | victim(T90) | bomb,
        ]
    ) == [
        ("Mk-82", False, 1, 0, [("T-90", 2, True)]),
        ("Mk-82", False, 1, 0, [("Ural-375", 1, False)]),
        ("M-61", False, 0, 0, []),
        ("Mk-82", False, 0, 0, [("T-90", 1, False)]),
    ]


def test_a_salvo_at_one_target() -> None:
    rocket = {"weapon": "S-8"}
    shots = [deed("shot", 2 + i, 10 + i / 10) | VIPER | rocket for i in range(4)]
    hits = [
        deed("hit", 10 + i, 15 + i / 10) | VIPER | victim(T90) | rocket
        for i in range(4)
    ]
    kill = deed("kill", 20, 15.3) | VIPER | victim(T90) | rocket
    found = attacks_of([*shots, *hits, kill])
    assert [len(struck) for *_, struck in found] == [1, 1, 1, 1]
    assert sum(destroyed for *_, struck in found for _, _, destroyed in struck) == 1


def test_the_order_does_not_tell_when_the_enemy_fired(
    foggy: Game, site: TheaterGroundObject
) -> None:
    log = log_text(
        [
            deed("shot", 2, 5) | VIPER,
            deed("shot", 3, 10) | SAM | victim(WINGMAN),
            deed("shot", 4, 15) | VIPER,
            deed("hit", 5, 90, cause=3) | SAM | victim(WINGMAN),
            # Nobody is named for this one.
            deed("kill", 6, 95) | victim(WINGMAN),
            deed("shot", 7, 100) | VIPER,
        ]
    )
    record = MissionRecord(DebriefLog.from_text(log), roster(site.id))
    data, _ = told(record, foggy, BLUE_GENERAL)
    assert [a.time for a in data.attacks] == [5, 15, 90, 95, 100]
    [loss] = data.losses
    assert loss.killer is None and loss.weapon is None
    assert loss.was_hit and loss.confirmed


def test_bombs_on_parked_aircraft_are_not_air_to_air() -> None:
    bomb, missile = {"weapon": "GBU-12"}, {"weapon": "AIM-9X"}
    depot = unit("target", 300, 0, "Warehouse", RED, STRUCTURE)
    flying = unit("target", 301, 0, "AGM_88", BLUE, WEAPON)
    boat = unit("initiator", 302, 0, "MOSCOW", RED, SHIP)
    found = attacks_of(
        [
            deed("shot", 2, 1) | VIPER | bomb,
            deed("shot", 3, 2) | VIPER | bomb,
            deed("hit", 4, 3, cause=2) | VIPER | victim(MIG) | bomb,
            deed("hit", 5, 3, cause=3) | VIPER | depot | bomb,
            deed("shot", 6, 4) | VIPER | victim(MIG) | missile,
            deed("shot", 7, 5) | VIPER | missile,
            deed("shot", 8, 6) | boat | flying | {"weapon": "SM"},
            deed("kill", 9, 7, cause=99) | boat | flying | {"weapon": "SM"},
            deed("shot", 10, 8) | VIPER | {"weapon": "Mk-82"},
        ]
    )
    assert [(weapon, at_air) for weapon, at_air, *_ in found] == [
        ("GBU-12", False),
        ("GBU-12", False),
        ("AIM-9X", True),
        ("AIM-9X", True),
        ("SM", True),
        ("Mk-82", False),
    ]


def test_asking_for_it(
    browsers: Browsers, owner: FakeOwner, record: MissionRecord
) -> None:
    path = "/api/host/debriefing/details"
    general = browsers.signed_in(AccountId.BLUE_GENERAL)
    assert ok(general.get(path)) is None
    assert not ok(general.get("/api/host/state"))["has_details"]
    owner.last_report = MissionReport(7, {}, {})
    owner.last_record = record
    assert ok(general.get("/api/host/state"))["has_details"]
    answer = general.get(path)
    assert ok(answer)["turn"] == 7
    assert "SECRET" not in answer.text
    assert browsers.anonymous().get(path).status_code == 401
