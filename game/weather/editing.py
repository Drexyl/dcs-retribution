"""Choosing the weather by hand."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum

from dcs.cloud_presets import CLOUD_PRESETS
from dcs.weather import Weather as PydcsWeather

from game.theater.seasonalconditions import SeasonalConditions
from game.timeofday import TimeOfDay
from .clouds import Clouds
from .weather import ClearSkies, Cloudy, Raining, Thunderstorm, Weather

BASE_LIMITS = (300, 5000)
THICKNESS_LIMITS = (200, 2000)
DENSITY_LIMITS = (0, 10)


class WeatherKind(Enum):
    CLEAR = "Clear"
    CLOUDS = "Clouds"
    RAIN = "Rain"
    THUNDERSTORM = "Thunderstorm"


WEATHER_CLASSES: dict[WeatherKind, type[Weather]] = {
    WeatherKind.CLEAR: ClearSkies,
    WeatherKind.CLOUDS: Cloudy,
    WeatherKind.RAIN: Raining,
    WeatherKind.THUNDERSTORM: Thunderstorm,
}

#: DCS's ready-made clouds only suit these.
KINDS_WITH_PRESETS = frozenset({WeatherKind.CLOUDS, WeatherKind.RAIN})


class WeatherError(Exception):
    """The message says what is wrong with the choice."""


@dataclass(frozen=True)
class WeatherChoice:
    kind: WeatherKind
    #: The name of one of DCS's cloud presets. The three below it then don't matter.
    preset: str | None
    base: int
    thickness: int
    density: int
    precipitation: str


def precipitation_name(value: PydcsWeather.Preceptions) -> str:
    return value.name.rstrip("_")


PRECIPITATIONS = {precipitation_name(p): p for p in PydcsWeather.Preceptions}


def choice_for(weather: Weather) -> WeatherChoice:
    kind = next(k for k, c in WEATHER_CLASSES.items() if isinstance(weather, c))
    clouds = weather.clouds
    if clouds is None:
        return WeatherChoice(kind, None, BASE_LIMITS[0], THICKNESS_LIMITS[0], 0, "None")
    preset = clouds.preset

    def within(value: int, limits: tuple[int, int]) -> int:
        return max(limits[0], min(limits[1], value))

    # Ready-made clouds have no thickness, and may be higher than custom ones.
    return WeatherChoice(
        kind,
        None if preset is None else preset.name,
        clouds.base if preset is not None else within(clouds.base, BASE_LIMITS),
        within(clouds.thickness, THICKNESS_LIMITS),
        within(clouds.density, DENSITY_LIMITS),
        precipitation_name(clouds.precipitation),
    )


def _check(name: str, value: int, low: float, high: float) -> None:
    if not low <= value <= high:
        raise WeatherError(f"The {name} must be from {low:.0f} to {high:.0f}.")


def _clouds_for(choice: WeatherChoice) -> Clouds:
    if choice.preset is not None:
        if choice.kind not in KINDS_WITH_PRESETS:
            raise WeatherError("That weather only works with custom clouds.")
        found = next(
            (p.value for p in CLOUD_PRESETS.values() if p.value.name == choice.preset),
            None,
        )
        if found is None:
            raise WeatherError("There is no such cloud preset.")
        _check("cloud base", choice.base, found.min_base, found.max_base)
        return Clouds(
            choice.base,
            density=0,
            thickness=0,
            precipitation=PydcsWeather.Preceptions.None_,
            preset=found,
        )
    if choice.precipitation not in PRECIPITATIONS:
        raise WeatherError("There is no such precipitation.")
    _check("cloud base", choice.base, *BASE_LIMITS)
    _check("cloud thickness", choice.thickness, *THICKNESS_LIMITS)
    _check("cloud density", choice.density, *DENSITY_LIMITS)
    return Clouds(
        choice.base,
        choice.density,
        choice.thickness,
        PRECIPITATIONS[choice.precipitation],
    )


def make_weather(
    choice: WeatherChoice,
    seasonal_conditions: SeasonalConditions,
    day: date,
    time_of_day: TimeOfDay,
) -> Weather:
    clouds = _clouds_for(choice)
    weather = WEATHER_CLASSES[choice.kind](seasonal_conditions, day, time_of_day)
    weather.clouds = clouds
    return weather
