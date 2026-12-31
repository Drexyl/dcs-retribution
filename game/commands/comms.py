"""Checks radio settings that a person typed in."""

from __future__ import annotations

import math
from collections.abc import Sequence

from dcs.task import Modulation

from game.radio.CallsignContainer import Callsign, CallsignContainer
from game.radio.radios import MHz, RadioFrequency, RadioRange, kHz
from game.radio.tacan import TacanBand, TacanChannel
from .errors import InvalidCommandError

#: For anything that isn't limited by the radio of a particular aircraft.
ANY_RADIO = (RadioRange(MHz(30), MHz(400), kHz(25)),)
LINK4_RANGE = (RadioRange(MHz(225), MHz(400), kHz(25)),)


def check_frequency(
    mhz: float, modulation: str, ranges: Sequence[RadioRange]
) -> RadioFrequency:
    if not math.isfinite(mhz):
        raise InvalidCommandError("Enter a frequency.")
    hertz = round(mhz * 1_000_000)
    in_range = [r for r in ranges if r.minimum.hertz <= hertz < r.maximum.hertz]
    if not in_range:
        allowed = ", ".join(f"{r.minimum.mhz:g}-{r.maximum.mhz:g}" for r in ranges)
        raise InvalidCommandError(f"The frequency must be within {allowed} MHz.")
    # kHz precision is the most that the mission can hold.
    if hertz % 1000:
        raise InvalidCommandError("Use at most three decimals for a frequency.")
    offered = {r.modulation.name: r.modulation for r in in_range}
    chosen: Modulation | None = offered.get(modulation)
    if chosen is None:
        # The radio offers only the other one here.
        chosen = in_range[0].modulation
    return RadioFrequency(hertz, chosen)


def check_tacan(number: int, band: str) -> TacanChannel:
    if not 1 <= number <= 126 or band not in ("X", "Y"):
        raise InvalidCommandError("TACAN channels run from 1X to 126Y.")
    return TacanChannel(number, TacanBand(band))


def check_beacon_name(name: str | None) -> str | None:
    if not name:
        return None
    if len(name) > 3 or not name.isascii() or not name.isalnum():
        raise InvalidCommandError("Beacon names are up to three letters or digits.")
    return name.upper()


def check_callsign(container: CallsignContainer, name: str, number: int) -> Callsign:
    if name not in container.available_callsigns:
        raise InvalidCommandError(f"{name} isn't one of the available callsigns.")
    if not 1 <= number <= 9:
        raise InvalidCommandError("Callsign numbers run from 1 to 9.")
    return Callsign(name, number)
