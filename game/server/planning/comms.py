"""Radio settings as the client sends and receives them."""

from __future__ import annotations

from pydantic import BaseModel

from game.radio.CallsignContainer import CallsignContainer
from game.radio.RadioFrequencyContainer import RadioFrequencyContainer
from game.radio.TacanContainer import TacanContainer
from game.radio.allocations import CommsAllocations
from game.radio.radios import RadioFrequency


class FrequencyJs(BaseModel):
    mhz: float
    #: "AM" or "FM".
    modulation: str
    warning: str | None = None

    class Config:
        title = "Frequency"

    @staticmethod
    def of(
        user: RadioFrequencyContainer,
        frequency: RadioFrequency | None,
        allocations: CommsAllocations,
    ) -> FrequencyJs | None:
        if frequency is None:
            return None
        return FrequencyJs(
            mhz=frequency.mhz,
            modulation=frequency.modulation.name,
            warning=allocations.frequency_warning(user, frequency),
        )


class TacanJs(BaseModel):
    channel: int
    band: str
    #: What the beacon sends as its name.
    name: str | None = None
    warning: str | None = None

    class Config:
        title = "Tacan"

    @staticmethod
    def of(user: TacanContainer, allocations: CommsAllocations) -> TacanJs | None:
        if user.tacan is None:
            return None
        return TacanJs(
            channel=user.tacan.number,
            band=user.tacan.band.value,
            name=user.tcn_name,
            warning=allocations.tacan_warning(user, user.tacan),
        )


class CallsignJs(BaseModel):
    name: str
    number: int

    class Config:
        title = "Callsign"

    @staticmethod
    def of(user: CallsignContainer) -> CallsignJs | None:
        callsign = user.callsign
        if callsign is None or callsign.name is None or callsign.nr is None:
            return None
        return CallsignJs(name=callsign.name, number=callsign.nr)
