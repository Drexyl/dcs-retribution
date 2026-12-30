"""What the app's own window can be asked to do by the page it shows."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class DesktopAction(Enum):
    NEW_GAME = "new_game"
    OPEN = "open"
    SAVE = "save"
    SAVE_AS = "save_as"
    PREFERENCES = "preferences"
    IMPORT_LAYOUTS = "import_layouts"
    SETTINGS = "settings"
    STATS = "stats"
    NOTES = "notes"
    LOGS = "logs"
    ABOUT = "about"
    EXIT = "exit"
    GENERATE_PRETENSE = "generate_pretense"
    CONDITIONS = "conditions"
    FINANCES = "finances"
    INTEL = "intel"
    AIR_WING = "air_wing"
    TRANSFERS = "transfers"
    PASS_TURN = "pass_turn"
    TAKE_OFF = "take_off"


#: Usable while no campaign is loaded.
WITHOUT_A_GAME = frozenset(
    {
        DesktopAction.NEW_GAME,
        DesktopAction.OPEN,
        DesktopAction.PREFERENCES,
        DesktopAction.IMPORT_LAYOUTS,
        DesktopAction.LOGS,
        DesktopAction.ABOUT,
        DesktopAction.EXIT,
    }
)


#: These must say which turn they are for, so that a double click can't end two.
ENDS_THE_TURN = frozenset({DesktopAction.PASS_TURN, DesktopAction.TAKE_OFF})


@dataclass(frozen=True)
class DesktopState:
    #: True if the simulation's speed can be controlled from the window.
    show_sim_speed: bool
    #: How many times faster than real time the simulation runs. 0 is paused.
    sim_speed: int
