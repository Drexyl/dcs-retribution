"""The weather in words, for the status cards."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from dcs.weather import CloudPreset, Weather as PydcsWeather

from game.timeofday import TimeOfDay
from game.utils import mps

if TYPE_CHECKING:
    from .conditions import Conditions


@dataclass(frozen=True)
class WindForecast:
    level: str
    knots: int
    direction: int


@dataclass(frozen=True)
class Forecast:
    clouds: str
    rain: str
    fog: str
    #: Such as "day-rain". Matches the icons in resources/ui/conditions.
    icon: str
    winds: list[WindForecast]

    @staticmethod
    def for_conditions(conditions: Conditions) -> Forecast:
        clouds, rain, fog, kind = _sky(conditions)
        time = "night" if conditions.time_of_day == TimeOfDay.Night else "day"
        wind = conditions.weather.wind
        return Forecast(
            clouds,
            rain,
            fog,
            f"{time}-{kind}",
            [
                WindForecast(
                    level, int(mps(at.speed or 0).knots), int(at.direction or 0)
                )
                for level, at in (
                    ("GL", wind.at_0m),
                    ("FL08", wind.at_2000m),
                    ("FL26", wind.at_8000m),
                )
            ],
        )


def _sky(conditions: Conditions) -> tuple[str, str, str, str]:
    clouds = conditions.weather.clouds
    if clouds is not None and clouds.preset is not None:
        return _sky_from_preset(clouds.preset)

    density = 0 if clouds is None else clouds.density
    precipitation = None if clouds is None else clouds.precipitation
    if not density:
        cover, kind = "Clear", "clear"
    elif density < 3:
        cover, kind = "Partly Cloudy", "partly-cloudy"
    elif density < 5:
        cover, kind = "Mostly Cloudy", "partly-cloudy"
    else:
        cover, kind = "Totally Cloudy", "partly-cloudy"

    rain = "No rain"
    if precipitation == PydcsWeather.Preceptions.Rain:
        rain, kind = "Rain", "rain"
    elif precipitation == PydcsWeather.Preceptions.Thunderstorm:
        rain, kind = "Thunderstorm", "thunderstorm"

    if conditions.weather.fog is None:
        return cover, rain, "No fog", kind
    visibility = round(conditions.weather.fog.visibility.nautical_miles, 1)
    kind = "cloudy-fog" if density > 1 else "fog"
    return cover, rain, f"Fog vis: {visibility}nm", kind


def _sky_from_preset(preset: CloudPreset) -> tuple[str, str, str, str]:
    # We get a description like the following for the cloud preset.
    #
    # 09 ##Two Layer Broken/Scattered \nMETAR:BKN 7.5/10 SCT 20/22 FEW41
    #
    # The second line is probably interesting but doesn't fit into the status card
    # currently, so for now just extract the first line.
    cover = preset.description.splitlines()[0].split("##")[1].strip()
    if "Rain" in preset.name:
        return cover, "Rain", "No fog", "rain"
    return cover, "No rain", "No fog", "partly-cloudy"
