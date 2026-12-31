"""Generates kneeboard pages relevant to the player's mission.

The player kneeboard includes the following information:

* Airfield (departure, arrival, divert) info.
* Flight plan (waypoint numbers, names, altitudes).
* Comm channels.
* AWACS info.
* Tanker info.
* JTAC info.
* A drawing of the target, known threats and what to do (targetkneeboards.py).

Things we should add:

* Flight plan ToT and fuel ladder (current have neither available).
* Support for planning an arrival/divert airfield separate from departure.
* Mission package infrastructure to include information about the larger
  mission, i.e. information about the escort flight for a strike package.
* Target information. Steerpoints, preplanned objectives, ToT, etc.

For multiplayer missions, a kneeboard will be generated per flight.
https://forums.eagle.ru/showthread.php?t=206360 claims that kneeboard pages can
only be added per airframe, so PvP missions where each side have the same
aircraft will be able to see the enemy's kneeboard for the same airframe.
"""

import datetime
import itertools
import math
import textwrap
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterator, List, Mapping, Optional, TYPE_CHECKING, Tuple

from PIL import Image, ImageDraw, ImageFont
from dcs import Point
from dcs.mission import Mission
from dcs.planes import F_15ESE
from suntime import Sun, SunTimeException  # type: ignore
from tabulate import tabulate

from game.ato.flighttype import FlightType
from game.ato.flightwaypoint import FlightWaypoint
from game.ato.flightwaypointtype import FlightWaypointType
from game.data.alic import AlicCodes
from game.dcs.aircrafttype import AircraftType
from game.intel.knowledge import fog_is_on, known_targets
from game.intel.photos import camera_range
from game.radio.radios import RadioFrequency
from game.runways import RunwayData
from game.theater import TheaterGroundObject, TheaterUnit
from game.theater.bullseye import Bullseye
from game.utils import Distance, UnitSystem, meters, mps, pounds
from game.weather.weather import Weather
from .aircraft.flightdata import FlightData
from .briefinggenerator import CommInfo, JtacInfo, MissionInfoGenerator
from .missiondata import AwacsInfo, TankerInfo
from .targetkneeboards import (
    CHECKLISTS,
    DrawnUnit,
    KnownSite,
    MOST_THREATS,
    MOST_UNITS,
    SURROUNDINGS,
    Target,
    cargo_of,
    distance_text,
    known_sites,
    places_of,
    positions_of,
    scale_for,
    threat_range_text,
    threats_near,
    true_bearing,
)
from ..persistency import kneeboards_dir

if TYPE_CHECKING:
    from game import Game


#: Where the approach to the target ends.
AT_THE_TARGET = {
    FlightWaypointType.TARGET_POINT,
    FlightWaypointType.TARGET_GROUP_LOC,
    FlightWaypointType.TARGET_SHIP,
    FlightWaypointType.CAS,
    FlightWaypointType.PATROL_TRACK,
    FlightWaypointType.PATROL,
    FlightWaypointType.FIELD_LANDING,
    FlightWaypointType.AIRDROP,
}


#: These have a place to protect or to land at, but nothing to look for.
WITHOUT_TARGET = {
    FlightType.BARCAP,
    FlightType.TARCAP,
    FlightType.HVA_CAP,
    FlightType.INTERCEPTION,
    FlightType.AEWC,
    FlightType.REFUELING,
    FlightType.RECOVERY,
    FlightType.TRANSPORT,
    FlightType.FERRY,
    FlightType.CSAR,
    FlightType.MEDEVAC,
    FlightType.RUNWAY_REPAIR,
}


class KneeboardPageWriter:
    """Creates kneeboard images."""

    def __init__(
        self, page_margin: int = 24, line_spacing: int = 12, dark_theme: bool = False
    ) -> None:
        if dark_theme:
            self.foreground_fill = (215, 200, 200)
            self.background_fill = (10, 5, 5)
        else:
            self.foreground_fill = (15, 15, 15)
            # Light grey rather than near-white: avoids glare under HDR / Auto-HDR
            # while staying perfectly readable in daylight.
            self.background_fill = (210, 210, 210)
        self.image_size = (960, 1080)
        self.image = Image.new("RGB", self.image_size, self.background_fill)
        # These font sizes create a relatively full page for current sorties. If
        # we start generating more complicated flight plans, or start including
        # more information in the comm ladder (the latter of which we should
        # probably do), we'll need to split some of this information off into a
        # second page.
        self.title_font = ImageFont.truetype(
            "courbd.ttf", 32, layout_engine=ImageFont.Layout.BASIC
        )
        self.heading_font = ImageFont.truetype(
            "courbd.ttf", 24, layout_engine=ImageFont.Layout.BASIC
        )
        self.content_font = ImageFont.truetype(
            "courbd.ttf", 16, layout_engine=ImageFont.Layout.BASIC
        )
        self.table_font = ImageFont.truetype(
            "courbd.ttf", 20, layout_engine=ImageFont.Layout.BASIC
        )
        self.draw = ImageDraw.Draw(self.image)
        self.page_margin = page_margin
        self.x = page_margin
        self.y = page_margin
        self.line_spacing = line_spacing
        self.text_buffer: List[str] = []

    @property
    def position(self) -> Tuple[int, int]:
        return self.x, self.y

    def text(
        self,
        text: str,
        font: Optional[ImageFont.FreeTypeFont] = None,
        fill: Optional[Tuple[int, int, int]] = None,
        wrap: bool = False,
    ) -> None:
        if font is None:
            font = self.content_font
        if fill is None:
            fill = self.foreground_fill

        if wrap:
            text = "\n".join(
                self.wrap_line_with_font(
                    line, self.image_size[0] - self.page_margin - self.x, font
                )
                for line in text.splitlines()
            )

        self.draw.text(self.position, text, font=font, fill=fill)
        box = self.draw.textbbox(self.position, text, font=font)
        height = abs(box[1] - box[3])  # abs(top - bottom) => offset
        self.y += height + self.line_spacing
        self.text_buffer.append(text)

    def flush_text_buffer(self) -> None:
        self.text_buffer = []

    def get_text_string(self) -> str:
        return "\n".join(x for x in self.text_buffer)

    def title(self, title: str) -> None:
        self.text(title, font=self.title_font, fill=self.foreground_fill)

    def heading(self, text: str) -> None:
        self.text(text, font=self.heading_font, fill=self.foreground_fill)

    def table(
        self,
        cells: List[List[str]],
        headers: Optional[List[str]] = None,
        font: Optional[ImageFont.FreeTypeFont] = None,
    ) -> None:
        if headers is None:
            headers = []
        if font is None:
            font = self.table_font
        table = tabulate(cells, headers=headers, numalign="right")
        self.text(table, font, fill=self.foreground_fill)

    def write(self, path: Path) -> None:
        self.image.save(path)
        path.with_suffix(".txt").write_text(self.get_text_string(), "utf8")

    @staticmethod
    def wrap_line(inputstr: str, max_length: int) -> str:
        if len(inputstr) <= max_length:
            return inputstr
        tokens = inputstr.split(" ")
        output = ""
        segments = []
        for token in tokens:
            combo = output + " " + token
            if len(combo) > max_length:
                combo = output + "\n" + token
                segments.append(combo)
                output = ""
            else:
                output = combo
        return "".join(segments + [output]).strip()

    @staticmethod
    def wrap_line_with_font(
        inputstr: str, max_width: int, font: ImageFont.FreeTypeFont
    ) -> str:
        if font.getlength(inputstr) <= max_width:
            return inputstr
        tokens = inputstr.split(" ")
        output = ""
        segments = []
        for token in tokens:
            combo = output + " " + token
            if font.getlength(combo) > max_width:
                segments.append(output + "\n")
                output = token
            else:
                output = combo
        return "".join(segments + [output]).strip()


class KneeboardPage:
    """Base class for all kneeboard pages."""

    def write(self, path: Path) -> None:
        """Writes the kneeboard page to the given path."""
        raise NotImplementedError


@dataclass(frozen=True)
class NumberedWaypoint:
    number: int
    waypoint: FlightWaypoint


class FlightPlanBuilder:
    WAYPOINT_DESC_MAX_LEN = 25

    def __init__(
        self,
        start_time: datetime.datetime,
        units: UnitSystem,
        hide_route: bool = False,
    ) -> None:
        self.hide_route = hide_route
        self.start_time = start_time
        self.rows: List[List[str]] = []
        self.target_points: List[NumberedWaypoint] = []
        self.last_waypoint: Optional[FlightWaypoint] = None
        self.units = units

    def add_waypoint(self, waypoint_num: int, waypoint: FlightWaypoint) -> None:
        if waypoint.waypoint_type == FlightWaypointType.TARGET_POINT:
            self.target_points.append(NumberedWaypoint(waypoint_num, waypoint))
            return

        if self.target_points:
            self.coalesce_target_points()
            self.target_points = []

        self.add_waypoint_row(NumberedWaypoint(waypoint_num, waypoint))
        self.last_waypoint = waypoint

    def coalesce_target_points(self) -> None:
        if len(self.target_points) <= 4:
            for steerpoint in self.target_points:
                self.add_waypoint_row(steerpoint)
            if self.target_points:
                self.last_waypoint = self.target_points[-1].waypoint
            return

        first_waypoint_num = self.target_points[0].number
        last_waypoint_num = self.target_points[-1].number

        self.rows.append(
            [
                f"{first_waypoint_num}-{last_waypoint_num}",
                "Target points",
                "0",
                self._waypoint_distance(self.target_points[0].waypoint),
                self._ground_speed(self.target_points[0].waypoint),
                self._format_time(self.target_points[0].waypoint.tot),
                self._format_time(self.target_points[0].waypoint.departure_time),
                self._format_min_fuel(self.target_points[0].waypoint.min_fuel),
            ]
        )
        self.last_waypoint = self.target_points[-1].waypoint

    def add_waypoint_row(self, waypoint: NumberedWaypoint) -> None:
        self.rows.append(
            [
                str(waypoint.number),
                KneeboardPageWriter.wrap_line(
                    self._name_of(waypoint.waypoint),
                    FlightPlanBuilder.WAYPOINT_DESC_MAX_LEN,
                ),
                self._format_alt(waypoint.waypoint.alt),
                self._waypoint_distance(waypoint.waypoint),
                self._waypoint_bearing(waypoint.waypoint),
                self._ground_speed(waypoint.waypoint),
                self._format_time(waypoint.waypoint.tot),
                self._format_time(waypoint.waypoint.departure_time),
                self._format_min_fuel(waypoint.waypoint.min_fuel),
            ]
        )

    @staticmethod
    def _format_time(time: datetime.datetime | None) -> str:
        if time is None:
            return ""
        return f"{time.strftime('%H:%M:%S')}{'Z' if time.tzinfo is not None else ''}"

    def _format_alt(self, alt: Distance) -> str:
        return f"{self.units.distance_short(alt):.0f}"

    def _name_of(self, waypoint: FlightWaypoint) -> str:
        if self.hide_route:
            return waypoint.waypoint_type.name.replace("_", " ").capitalize()
        return waypoint.display_name

    def _waypoint_distance(self, waypoint: FlightWaypoint) -> str:
        if self.last_waypoint is None or self.hide_route:
            return "-"

        distance = meters(
            self.last_waypoint.position.distance_to_point(waypoint.position)
        )

        return f"{self.units.distance_long(distance):.1f}"

    def _waypoint_bearing(self, waypoint: FlightWaypoint) -> str:
        if self.last_waypoint is None or self.hide_route:
            return "-"
        bearing = true_bearing(self.last_waypoint.position, waypoint.position)

        return f"{round(bearing) % 360}"

    def _ground_speed(self, waypoint: FlightWaypoint) -> str:
        if self.hide_route:
            # With the times, it would tell the distance.
            return "-"
        if self.last_waypoint is None:
            return "-"

        if waypoint.tot is None:
            return "-"

        if self.last_waypoint.departure_time is not None:
            last_time = self.last_waypoint.departure_time
        elif self.last_waypoint.tot is not None:
            last_time = self.last_waypoint.tot
        else:
            return "-"

        if (waypoint.tot - last_time).total_seconds() == 0.0:
            return "-"

        speed = mps(
            self.last_waypoint.position.distance_to_point(waypoint.position)
            / (waypoint.tot - last_time).total_seconds()
        )

        return f"{self.units.speed(speed):.0f}"

    def _format_min_fuel(self, min_fuel: Optional[float]) -> str:
        if self.hide_route:
            return ""
        if min_fuel is None:
            return ""

        mass = pounds(min_fuel)
        return f"{math.ceil(self.units.mass(mass) / 100) * 100:.0f}"

    def build(self) -> List[List[str]]:
        if self.target_points:
            self.coalesce_target_points()
            self.target_points = []
        return self.rows


class BriefingPage(KneeboardPage):
    """A kneeboard page containing briefing information."""

    def __init__(
        self,
        flight: FlightData,
        bullseye: Bullseye,
        weather: Weather,
        start_time: datetime.datetime,
        dark_kneeboard: bool,
        atis: Mapping[str, RadioFrequency],
        hide_route: bool = False,
    ) -> None:
        self.flight = flight
        #: For types that the enemy flies too: neither names of targets nor directions.
        self.hide_route = hide_route
        #: ATIS frequencies by the name of the airfield.
        self.atis = atis
        self.bullseye = bullseye
        self.weather = weather
        self.start_time = start_time
        self.dark_kneeboard = dark_kneeboard
        self.flight_plan_font = ImageFont.truetype(
            "courbd.ttf",
            16,
            layout_engine=ImageFont.Layout.BASIC,
        )

    def write(self, path: Path) -> None:
        writer = KneeboardPageWriter(dark_theme=self.dark_kneeboard)
        if self.flight.custom_name and not self.hide_route:
            custom_name_title = ' ("{}")'.format(self.flight.custom_name)
        else:
            custom_name_title = ""
        writer.title(f"{self.flight.callsign} Mission Info{custom_name_title}")

        # TODO: Handle carriers.
        writer.heading("Airfield Info")
        writer.table(
            [
                self.airfield_info_row("Departure", self.flight.departure),
                self.airfield_info_row("Arrival", self.flight.arrival),
                self.airfield_info_row("Divert", self.flight.divert),
            ],
            headers=["", "Airbase", "ATC", "TCN", "I(C)LS", "RWY"],
        )

        writer.heading(
            f"Flight Plan ({self.flight.squadron.aircraft.variant_id} - "
            f"{self.flight.flight_type.value})"
        )

        units = self.flight.aircraft_type.kneeboard_units

        flight_plan_builder = FlightPlanBuilder(
            self.start_time, units, hide_route=self.hide_route
        )
        for num, waypoint in enumerate(self.flight.waypoints):
            flight_plan_builder.add_waypoint(num, waypoint)

        uom_row = [
            [
                "",
                "",
                units.distance_short_uom,
                units.distance_long_uom,
                "T",
                units.speed_uom,
                "",
                "",
                units.mass_uom,
            ]
        ]

        writer.table(
            flight_plan_builder.build() + uom_row,
            headers=[
                "#",
                "Action",
                "Alt",
                "Dist",
                "Brg",
                "GSPD",
                "Time",
                "Departure",
                "Min fuel",
            ],
            font=self.flight_plan_font,
        )

        writer.text(f"Bullseye: {self.bullseye.position.latlng().format_dms()}")

        qnh_in_hg = f"{self.weather.atmospheric.qnh.inches_hg:.2f}"
        qnh_mm_hg = f"{self.weather.atmospheric.qnh.mm_hg:.1f}"
        qnh_hpa = f"{self.weather.atmospheric.qnh.hecto_pascals:.1f}"
        writer.text(
            f"Temperature: {round(self.weather.atmospheric.temperature_celsius)} °C at sea level"
        )
        writer.text(f"QNH: {qnh_in_hg} inHg / {qnh_mm_hg} mmHg / {qnh_hpa} hPa")
        writer.text(
            f"Turbulence: {round(self.weather.atmospheric.turbulence_per_10cm)} per 10cm at ground level."
        )
        writer.text(
            f"Wind: {self.weather.wind.at_0m.direction}°"
            f" / {round(mps(self.weather.wind.at_0m.speed).knots)}kts (0ft)"
            f" ; {self.weather.wind.at_2000m.direction}°"
            f" / {round(mps(self.weather.wind.at_2000m.speed).knots)}kts (~6500ft)"
            f" ; {self.weather.wind.at_8000m.direction}°"
            f" / {round(mps(self.weather.wind.at_8000m.speed).knots)}kts (~26000ft)"
        )
        c = self.weather.clouds
        writer.text(
            f'Cloud base: {f"{int(round(meters(c.base).feet, -2))}ft" if c else "CAVOK"}'
            f'{f", {c.preset.ui_name[:-2]}" if c and c.preset else ""}'
        )

        fl = self.flight

        start_pos = fl.waypoints[0].position.latlng()
        sun = Sun(start_pos.lat, start_pos.lng)

        date = fl.squadron.coalition.game.date
        dt = datetime.datetime(date.year, date.month, date.day)
        tz = fl.squadron.coalition.game.theater.timezone

        # Get today's sunrise and sunset in UTC
        try:
            rise_utc = sun.get_sunrise_time(dt)
            rise = rise_utc + tz.utcoffset(sun.get_sunrise_time(dt))
        except SunTimeException:
            rise_utc = None
            rise = None

        try:
            set_utc = sun.get_sunset_time(dt)
            sunset = set_utc + tz.utcoffset(sun.get_sunset_time(dt))
        except SunTimeException:
            set_utc = None
            sunset = None

        writer.text(
            f"Sunrise - Sunset: {rise.strftime('%H:%M') if rise else 'N/A'} - {sunset.strftime('%H:%M') if sunset else 'N/A'}"
            f" ({rise_utc.strftime('%H:%M') if rise_utc else 'N/A'} - {set_utc.strftime('%H:%M') if set_utc else 'N/A'} UTC)"
        )

        # Bingo follows from the distance to the farthest waypoint.
        if fl.bingo_fuel and fl.joker_fuel and not self.hide_route:
            writer.table(
                [
                    [
                        f"{units.mass(pounds(fl.bingo_fuel)):.0f} {units.mass_uom}",
                        f"{units.mass(pounds(fl.joker_fuel)):.0f} {units.mass_uom}",
                    ]
                ],
                ["Bingo", "Joker"],
            )

        if any(self.flight.laser_codes):
            codes: list[list[str]] = []
            for idx, code in enumerate(self.flight.laser_codes, start=1):
                codes.append([str(idx), "" if code is None else str(code)])
            writer.table(codes, ["#", "Laser Code"])

        writer.write(path)

    def airfield_info_row(
        self, row_title: str, runway: Optional[RunwayData]
    ) -> List[str]:
        """Creates a table row for a given airfield.

        Args:
            row_title: Purpose of the airfield. e.g. "Departure", "Arrival" or
                "Divert".
            runway: The runway described by this row.

        Returns:
            A list of strings to be used as a row of the airfield table.
        """
        if runway is None:
            return [row_title, "", "", "", "", ""]

        atc = ""
        if runway.atc is not None:
            atc = self.format_frequency(runway.atc)
        if (atis := self.atis.get(runway.airfield_name)) is not None:
            atc = f"{atc}\nATIS {atis}".strip()
        if runway.tacan is None:
            tacan = ""
        else:
            tacan = str(runway.tacan)
        if runway.ils is not None:
            ils = str(runway.ils)
        elif runway.icls is not None:
            ils = str(runway.icls)
        else:
            ils = ""
        return [
            row_title,
            "\n".join(textwrap.wrap(runway.airfield_name, width=17)),
            atc,
            tacan,
            ils,
            runway.runway_name,
        ]

    def format_frequency(self, frequency: RadioFrequency) -> str:
        channel = self.flight.channel_for(frequency)
        if channel is None:
            return str(frequency)

        channel_name = self.flight.aircraft_type.channel_name(
            channel.radio_id, channel.channel
        )
        return f"{channel_name}\n{frequency}"


class SupportPage(KneeboardPage):
    """A kneeboard page containing information about support units."""

    JTAC_REGION_MAX_LEN = 25

    def __init__(
        self,
        flight: FlightData,
        package_flights: List[FlightData],
        comms: List[CommInfo],
        awacs: List[AwacsInfo],
        tankers: List[TankerInfo],
        jtacs: List[JtacInfo],
        start_time: datetime.datetime,
        dark_kneeboard: bool,
        hide_route: bool = False,
    ) -> None:
        self.flight = flight
        #: As on the briefing page: names that players gave may tell the target.
        self.hide_route = hide_route
        self.package_flights = package_flights
        self.comms = list(comms)
        self.awacs = awacs
        self.tankers = tankers
        self.jtacs = jtacs
        self.start_time = start_time
        self.dark_kneeboard = dark_kneeboard
        flight_name = "Flight"
        if self.flight.custom_name and not self.hide_route:
            flight_name = self.flight.custom_name
        self.comms.append(CommInfo(flight_name, self.flight.intra_flight_channel))

    def write(self, path: Path) -> None:
        writer = KneeboardPageWriter(dark_theme=self.dark_kneeboard)
        if self.flight.custom_name and not self.hide_route:
            custom_name_title = ' ("{}")'.format(self.flight.custom_name)
        else:
            custom_name_title = ""
        writer.title(f"{self.flight.callsign} Support Info{custom_name_title}")

        # Package Section
        package = self.flight.package
        is_named = package.custom_name and not self.hide_route
        custom = f' "{package.custom_name}"' if is_named else ""
        writer.heading(f"{package.package_description} Package{custom}")
        freq = self.format_frequency(package.frequency).replace("\n", " - ")
        writer.text(f"  FREQ: {freq}", font=writer.table_font)
        tot = self._format_time(package.time_over_target)
        writer.text(f"  TOT: {tot}", font=writer.table_font)
        comm_ladder = []
        for comm in self.comms:
            comm_ladder.append(
                [
                    comm.name,
                    str(self.flight.flight_type),
                    KneeboardPageWriter.wrap_line(str(self.flight.aircraft_type), 23),
                    str(len(self.flight.units)),
                    self.format_frequency(comm.freq),
                ]
            )
        for f in self.package_flights:
            callsign = f.callsign
            if f.custom_name and not self.hide_route:
                callsign = f"{callsign}\n({f.custom_name})"
            comm_ladder.append(
                [
                    callsign,
                    str(f.flight_type),
                    KneeboardPageWriter.wrap_line(str(f.aircraft_type), 23),
                    str(len(f.units)),
                    self.format_frequency(f.intra_flight_channel),
                ]
            )

        writer.table(comm_ladder, headers=["Callsign", "Task", "Type", "#A/C", "FREQ"])

        # AEW&C
        writer.heading("AEW&C")
        aewc_ladder = []

        for single_aewc in self.awacs:
            if single_aewc.depature_location is None:
                tot = "-"
                tos = "-"
            else:
                tot = self._format_time(single_aewc.start_time)
                tos = self._format_duration(
                    single_aewc.end_time - single_aewc.start_time
                )

            aewc_ladder.append(
                [
                    str(single_aewc.callsign),
                    self.format_frequency(single_aewc.freq),
                    str(single_aewc.depature_location),
                    "TOT: " + tot + "\n" + "TOS: " + tos,
                ]
            )

        writer.table(
            aewc_ladder,
            headers=["Callsign", "FREQ", "Departure", "TOT / TOS"],
        )

        comm_ladder = []
        writer.heading("Tankers")
        for tanker in self.tankers:
            tot = self._format_time(tanker.start_time)
            tos = self._format_duration(tanker.end_time - tanker.start_time)
            comm_ladder.append(
                [
                    tanker.callsign,
                    "Tanker",
                    KneeboardPageWriter.wrap_line(tanker.variant, 21),
                    str(tanker.tacan) if tanker.tacan else "N/A",
                    self.format_frequency(tanker.freq),
                    "TOT: " + tot + "\n" + "TOS: " + tos,
                ]
            )

        writer.table(
            comm_ladder,
            headers=["Callsign", "Task", "Type", "TACAN", "FREQ", "TOT / TOS"],
        )

        writer.heading("JTAC")
        jtacs = []
        for jtac in self.jtacs:
            jtacs.append(
                [
                    jtac.callsign,
                    KneeboardPageWriter.wrap_line(
                        jtac.region,
                        self.JTAC_REGION_MAX_LEN,
                    ),
                    jtac.code,
                    self.format_frequency(jtac.freq),
                ]
            )
        writer.table(jtacs, headers=["Callsign", "Region", "Laser Code", "FREQ"])

        writer.write(path)

    def format_frequency(self, frequency: Optional[RadioFrequency]) -> str:
        if frequency is None:
            return ""
        channel = self.flight.channel_for(frequency)
        if channel is None:
            return str(frequency)

        channel_name = self.flight.aircraft_type.channel_name(
            channel.radio_id, channel.channel
        )
        return f"{channel_name}\n{frequency}"

    @staticmethod
    def _format_time(time: datetime.datetime | None) -> str:
        if time is None:
            return ""
        return f"{time.strftime('%H:%M:%S')}{'Z' if time.tzinfo is not None else ''}"

    @staticmethod
    def _format_duration(time: Optional[datetime.timedelta]) -> str:
        if time is None:
            return ""
        time -= datetime.timedelta(microseconds=time.microseconds)
        return f"{time}"


class SeadTaskPage(KneeboardPage):
    """A kneeboard page containing SEAD/DEAD target information."""

    def __init__(self, flight: FlightData, dark_kneeboard: bool) -> None:
        self.flight = flight
        self.dark_kneeboard = dark_kneeboard

    @property
    def target_units(self) -> Iterator[TheaterUnit]:
        if isinstance(self.flight.package.target, TheaterGroundObject):
            yield from known_targets(
                self.flight.squadron.coalition, self.flight.package.target
            )

    @staticmethod
    def alic_for(unit: TheaterUnit) -> str:
        try:
            return str(AlicCodes.code_for(unit))
        except KeyError:
            return ""

    def write(self, path: Path) -> None:
        writer = KneeboardPageWriter(dark_theme=self.dark_kneeboard)
        if self.flight.custom_name:
            custom_name_title = ' ("{}")'.format(self.flight.custom_name)
        else:
            custom_name_title = ""
        task = "DEAD" if self.flight.flight_type == FlightType.DEAD else "SEAD"
        writer.title(f"{self.flight.callsign} {task} Target Info{custom_name_title}")

        writer.table(
            [self.target_info_row(t) for t in self.target_units],
            headers=["Description", "ALIC", "Location"],
        )

        writer.write(path)

    def target_info_row(self, unit: TheaterUnit) -> List[str]:
        ll = unit.position.latlng()
        unit_type = unit.type
        name = unit.name if unit_type is None else unit_type.name
        return [
            name,
            self.alic_for(unit),
            ll.format_dms(include_decimal_seconds=True),
        ]


class StrikeTaskPage(KneeboardPage):
    """A kneeboard page containing strike target information."""

    WAYPOINT_DESC_MAX_LEN = 35

    def __init__(self, flight: FlightData, dark_kneeboard: bool) -> None:
        self.flight = flight
        self.dark_kneeboard = dark_kneeboard

    @property
    def targets(self) -> Iterator[NumberedWaypoint]:
        for idx, waypoint in enumerate(self.flight.waypoints):
            if waypoint.waypoint_type == FlightWaypointType.TARGET_POINT:
                yield NumberedWaypoint(idx, waypoint)

    def write(self, path: Path) -> None:
        writer = KneeboardPageWriter(dark_theme=self.dark_kneeboard)
        if self.flight.custom_name:
            custom_name_title = ' ("{}")'.format(self.flight.custom_name)
        else:
            custom_name_title = ""
        writer.title(f"{self.flight.callsign} Strike Task Info{custom_name_title}")

        is_f15e = self.flight.units[0].unit_type == F_15ESE
        writer.table(
            [
                [
                    str(target.number),
                    writer.wrap_line(
                        self._target_description(
                            target.waypoint.display_name, i, is_f15e
                        ),
                        self.WAYPOINT_DESC_MAX_LEN,
                    ),
                    target.waypoint.position.latlng().format_dms(
                        include_decimal_seconds=True
                    ),
                ]
                for i, target in enumerate(self.targets)
            ],
            headers=["STPT", "Description", "Location"],
        )

        writer.write(path)

    @staticmethod
    def _target_description(display_name: str, index: int, is_f15e: bool) -> str:
        """The Strike Task 'Description' cell for one target.

        Built from the waypoint's display_name so a player's rename shows here too, and
        NOT written back to the waypoint: the F15E DTC data-cartridge slot reference stays
        confined to this page. (The previous code mutated pretty_name in place, which both
        leaked the DTC tag into the list / flight-plan kneeboard and, once renames moved to
        custom_name, regressed this page to the long auto name.)
        """
        if is_f15e:
            # Slot math must match the CDU data-cartridge programming in
            # PydcsWaypointBuilder.register_special_strike_points ("M{i//8+1}.{i%8+1}")
            # so the kneeboard label points at the slot the jet was actually programmed
            # with -- 8 minor slots per major group.
            return f"{display_name} (DTC M{(index // 8) + 1}.{index % 8 + 1})"
        return display_name


class ReconTaskPage(KneeboardPage):
    """A kneeboard page for photo runs."""

    WAYPOINT_DESC_MAX_LEN = 25

    def __init__(
        self, flight: FlightData, pilot_works_camera: bool, dark_kneeboard: bool
    ) -> None:
        self.flight = flight
        self.pilot_works_camera = pilot_works_camera
        self.dark_kneeboard = dark_kneeboard

    @property
    def photo_points(self) -> Iterator[NumberedWaypoint]:
        for idx, waypoint in enumerate(self.flight.waypoints):
            if waypoint.waypoint_type is FlightWaypointType.TARGET_GROUP_LOC:
                yield NumberedWaypoint(idx, waypoint)

    @property
    def instructions(self) -> list[str]:
        reach = camera_range(self.flight.aircraft_type.helicopter).nautical_miles
        if self.pilot_works_camera:
            camera = [
                "Camera: F10 menu, Task TARS. Start filming before the first point and "
                "stop after the last one.",
                "Keep the wings level and the nose steady while filming. The camera "
                f"reaches {reach:.0f} NM to either side.",
            ]
        else:
            camera = ["The camera works by itself between the points."]
        return camera + ["The pictures only count if you land at a friendly base."]

    def write(self, path: Path) -> None:
        writer = KneeboardPageWriter(dark_theme=self.dark_kneeboard)
        name = f' ("{self.flight.custom_name}")' if self.flight.custom_name else ""
        writer.title(f"{self.flight.callsign} Recon Task Info{name}")
        writer.table(
            [
                [
                    str(point.number),
                    writer.wrap_line(
                        point.waypoint.display_name, self.WAYPOINT_DESC_MAX_LEN
                    ),
                    point.waypoint.position.latlng().format_dms(
                        include_decimal_seconds=True
                    ),
                    f"{point.waypoint.alt.feet:.0f} ft "
                    + ("AGL" if point.waypoint.alt_type == "RADIO" else "MSL"),
                ]
                for point in self.photo_points
            ],
            headers=["STPT", "Description", "Location", "Altitude"],
        )
        for line in self.instructions:
            writer.text(line, wrap=True)
        writer.write(path)


class TargetPage(KneeboardPage):
    """A drawing of the target, with its coordinates and what is known about it."""

    SIZE = 560

    def __init__(
        self,
        flight: FlightData,
        target: Target,
        surroundings: list[KnownSite],
        dark_kneeboard: bool,
    ) -> None:
        self.flight = flight
        self.target = target
        self.dark_kneeboard = dark_kneeboard
        # Readable against the background, which is almost black or light grey.
        self.enemy = (255, 110, 100) if dark_kneeboard else (170, 20, 20)
        self.destroyed = (160, 160, 160) if dark_kneeboard else (90, 90, 90)
        self.route = (120, 170, 255) if dark_kneeboard else (30, 80, 180)
        self.surroundings = [
            site
            for site in surroundings
            if site != target.site
            and site.position.distance_to_point(target.position) <= SURROUNDINGS.meters
        ]

    @property
    def units(self) -> tuple[DrawnUnit, ...]:
        return self.target.site.units if self.target.site is not None else ()

    @property
    def extent(self) -> float:
        """Meters from the middle of the drawing to its edge."""
        if self.target.radius:
            return self.target.radius * 1.2
        if self.units:
            distances = (
                u.position.distance_to_point(self.target.position) for u in self.units
            )
            return min(20000.0, max(150.0, max(distances) * 1.25))
        if self.surroundings or self.target.enemy_heading is not None:
            return SURROUNDINGS.meters
        return 2000.0

    def write(self, path: Path) -> None:
        writer = KneeboardPageWriter(dark_theme=self.dark_kneeboard)
        flight = self.flight
        writer.title(f"{flight.callsign} {flight.flight_type} Target")
        name = "\n".join(textwrap.wrap(self.target.name, 60)[:2])
        writer.heading(name)
        dms, grid = positions_of(self.target.position)
        what = "Middle of the area" if self.target.radius else "Position"
        writer.text(f"{what}: {dms}", font=writer.table_font)
        writer.text(f"MGRS: {grid}", font=writer.table_font)
        site = self.target.site
        if site is not None and site.summary:
            writer.text(f"Intelligence: {site.summary}", wrap=True)
        if site is not None and site.threat_range:
            text = f"Threat range: {threat_range_text(site)} NM"
            if site.is_range_assumed:
                text += " (assumed: what is there isn't known)"
            writer.text(text)
        self._draw(writer)
        self._list_units(writer)
        writer.write(path)

    def _draw(self, writer: KneeboardPageWriter) -> None:
        draw, ink = writer.draw, writer.foreground_fill
        left = (writer.image_size[0] - self.SIZE) // 2
        top, half = writer.y, self.SIZE / 2
        box = (left, top, left + self.SIZE, top + self.SIZE)
        draw.rectangle(box, outline=ink, width=2)
        middle = self.target.position
        scale = half / self.extent

        def place(point: Point) -> tuple[float, float]:
            # x is north and y is east.
            return (
                left + half + (point.y - middle.y) * scale,
                top + half - (point.x - middle.x) * scale,
            )

        def is_inside(at: tuple[float, float], edge: float = 8) -> bool:
            return (
                box[0] + edge < at[0] < box[2] - edge
                and box[1] + edge < at[1] < box[3] - edge
            )

        cx, cy = place(middle)
        draw.line((cx, box[1], cx, box[3]), fill=self.destroyed)
        draw.line((box[0], cy, box[2], cy), fill=self.destroyed)
        if self.target.radius:
            r = self.target.radius * scale
            draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=self.enemy, width=3)
        if (enemy := self.target.enemy_heading) is not None:
            self._draw_front(writer, (cx, cy), math.radians(enemy))
        self._draw_approach(writer, box)
        for number, unit in enumerate(self.units, start=1):
            at = place(unit.position)
            if is_inside(at):
                self._draw_unit(writer, at, unit.alive)
                if number <= MOST_UNITS:
                    draw.text(
                        (at[0] + 9, at[1] - 9), str(number), ink, writer.content_font
                    )
        for site in self.surroundings:
            at = place(site.position)
            if is_inside(at):
                x, y = at
                shape = [(x, y - 9), (x + 9, y + 7), (x - 9, y + 7)]
                draw.polygon(shape, outline=self.enemy, width=2)
                text = site.name[:18]
                width = writer.content_font.getlength(text)
                x = x + 12 if x + 12 + width < box[2] else x - 12 - width
                draw.text((x, y - 9), text, ink, writer.content_font)
        length = scale_for(self.extent)
        x, y = box[0] + 14, box[3] - 16
        draw.line((x, y, x + length * scale, y), fill=ink, width=3)
        draw.text((x, y - 22), distance_text(length), ink, writer.content_font)
        x, y = box[2] - 24, box[1] + 14
        draw.polygon([(x, y), (x + 8, y + 22), (x - 8, y + 22)], fill=ink)
        draw.text((x - 5, y + 24), "N", ink, writer.content_font)
        writer.y = top + self.SIZE + writer.line_spacing

    def _draw_front(
        self, writer: KneeboardPageWriter, at: tuple[float, float], enemy: float
    ) -> None:
        x, y = at
        dx, dy = math.sin(enemy), -math.cos(enemy)
        length = self.SIZE * 0.3
        for side, color in ((1, self.enemy), (-1, self.route)):
            mx, my = x + dx * 4 * side, y + dy * 4 * side
            writer.draw.line(
                (
                    mx - dy * length,
                    my + dx * length,
                    mx + dy * length,
                    my - dx * length,
                ),
                fill=color,
                width=4,
            )
            text = "ENEMY" if side > 0 else "FRIENDLY"
            width = writer.content_font.getlength(text)
            writer.draw.text(
                (x + dx * 60 * side - width / 2, y + dy * 60 * side - 8),
                text,
                color,
                writer.content_font,
            )

    def _draw_approach(
        self, writer: KneeboardPageWriter, box: tuple[int, int, int, int]
    ) -> None:
        """An arrow at the edge, for the direction that the flight comes from."""
        before = None
        for waypoint in self.flight.waypoints:
            distance = waypoint.position.distance_to_point(self.target.position)
            if waypoint.waypoint_type in AT_THE_TARGET:
                break
            if waypoint.waypoint_type is not FlightWaypointType.BULLSEYE:
                before = waypoint.position if distance > self.extent else before
        else:
            return
        if before is None:
            return
        to = math.radians(before.heading_between_point(self.target.position))
        x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        far, near = self.SIZE / 2 - 14, self.SIZE / 2 - 80
        dx, dy = math.sin(to), -math.cos(to)
        tip = (x - dx * near, y - dy * near)
        writer.draw.line((x - dx * far, y - dy * far, *tip), fill=self.route, width=4)
        for turn in (150, -150):
            a = to + math.radians(turn)
            end = (tip[0] + 16 * math.sin(a), tip[1] - 16 * math.cos(a))
            writer.draw.line((*tip, *end), fill=self.route, width=4)

    def _draw_unit(
        self, writer: KneeboardPageWriter, at: tuple[float, float], alive: bool
    ) -> None:
        x, y = at
        if alive:
            writer.draw.rectangle((x - 5, y - 5, x + 5, y + 5), fill=self.enemy)
            return
        for d in (1, -1):
            writer.draw.line(
                (x - 6, y - 6 * d, x + 6, y + 6 * d), fill=self.destroyed, width=3
            )

    def _list_units(self, writer: KneeboardPageWriter) -> None:
        if not self.units:
            if self.target.radius:
                writer.text("It is somewhere in the circle.")
            elif self.target.site is not None:
                writer.text("What is there isn't known.")
            return
        rows = [
            f"{number:>2} {unit.name[:26]}{'' if unit.alive else ' (destroyed)'}"
            for number, unit in enumerate(self.units[:MOST_UNITS], start=1)
        ]
        half = math.ceil(len(rows) / 2)
        for first, second in itertools.zip_longest(
            rows[:half], rows[half:], fillvalue=""
        ):
            writer.text(f"{first:<46} {second}")
        if len(self.units) > MOST_UNITS:
            writer.text(f"and {len(self.units) - MOST_UNITS} more")


class ThreatPage(KneeboardPage):
    """The known air defences along the route."""

    def __init__(
        self, flight: FlightData, bullseye: Bullseye, dark_kneeboard: bool
    ) -> None:
        self.flight = flight
        self.bullseye = bullseye
        self.dark_kneeboard = dark_kneeboard
        self.threats = threats_near(flight)

    def write(self, path: Path) -> None:
        writer = KneeboardPageWriter(dark_theme=self.dark_kneeboard)
        writer.title(f"{self.flight.callsign} Threats")
        rows = []
        for threat in self.threats[:MOST_THREATS]:
            site = threat.site
            start = self.bullseye.position
            bearing = round(true_bearing(start, site.position)) % 360
            miles = meters(start.distance_to_point(site.position)).nautical_miles
            rows.append(
                [
                    site.name[:20],
                    (site.main_type or "unknown")[:26],
                    threat_range_text(site),
                    f"{bearing:03}/{miles:.0f}",
                    f"{meters(threat.passes).nautical_miles:.0f}"
                    f"{' IN RANGE' if threat.is_in_range else ''}",
                    threat.leg_text,
                ]
            )
        writer.table(
            rows,
            headers=["Site", "Type", "Range", "Bullseye", "You pass at", "STPT"],
            font=writer.content_font,
        )
        if len(self.threats) > MOST_THREATS:
            writer.text(f"and {len(self.threats) - MOST_THREATS} more")
        writer.text(
            "The worst come first. Distances are in nautical miles. STPT is the part of "
            "the route that comes closest. Bearings from the bullseye are true. "
            "15? is an assumed range: what is there isn't known.",
            wrap=True,
        )
        if any(t.site.summary for t in self.threats):
            writer.text(
                "These are only the sites that we know of. They may have moved.",
                wrap=True,
            )
        writer.write(path)


class TaskPage(KneeboardPage):
    """What to do on one of the less usual missions, where, and with what aboard."""

    def __init__(self, flight: FlightData, dark_kneeboard: bool) -> None:
        self.flight = flight
        self.dark_kneeboard = dark_kneeboard

    def write(self, path: Path) -> None:
        writer = KneeboardPageWriter(dark_theme=self.dark_kneeboard)
        flight = self.flight
        writer.title(f"{flight.callsign} {flight.flight_type}")
        for number, line in enumerate(CHECKLISTS.get(flight.flight_type, ()), start=1):
            writer.text(f"{number}. {line}", font=writer.table_font, wrap=True)
        rows = []
        for number, name, position in places_of(flight):
            dms, grid = positions_of(position)
            rows.append([str(number), name, f"{dms}\n{grid}"])
        if rows:
            writer.heading("Places")
            writer.table(rows, headers=["STPT", "Place", "Position"])
        if cargo := cargo_of(flight):
            writer.heading("Load")
            for line in cargo:
                writer.text(line, font=writer.table_font, wrap=True)
        writer.write(path)


class SharedTypePage(KneeboardPage):
    """In place of what the enemy must not read."""

    def __init__(self, aircraft: AircraftType, dark_kneeboard: bool) -> None:
        self.aircraft = aircraft
        self.dark_kneeboard = dark_kneeboard

    def write(self, path: Path) -> None:
        writer = KneeboardPageWriter(dark_theme=self.dark_kneeboard)
        writer.title("Targets and threats")
        writer.text(
            f"Players of both sides can fly the {self.aircraft}, and DCS shows its "
            "kneeboard to all of them. The pages about targets and threats are left "
            "out, and so are bingo fuel, names, distances and directions, because "
            "they would tell the enemy what you know. You find them on the map of the "
            "campaign. The notes of the campaign stay visible to everybody.",
            font=writer.table_font,
            wrap=True,
        )
        writer.write(path)


class NotesPage(KneeboardPage):
    """A kneeboard page containing the campaign owner's notes."""

    def __init__(
        self,
        notes: str,
        dark_kneeboard: bool,
    ) -> None:
        self.notes = notes
        self.dark_kneeboard = dark_kneeboard

    def write(self, path: Path) -> None:
        writer = KneeboardPageWriter(dark_theme=self.dark_kneeboard)
        writer.title(f"Notes")
        writer.text(self.notes, wrap=True)
        writer.write(path)


class KneeboardGenerator(MissionInfoGenerator):
    """Creates kneeboard pages for each client flight in the mission."""

    def __init__(
        self,
        mission: Mission,
        game: "Game",
        atis: Optional[Mapping[str, RadioFrequency]] = None,
    ) -> None:
        super().__init__(mission, game)
        self.atis = atis or {}
        self.dark_kneeboard = self.game.settings.generate_dark_kneeboard and (
            self.mission.start_time.hour > 19 or self.mission.start_time.hour < 7
        )

    def generate(self) -> None:
        """Generates a kneeboard per client flight."""
        temp_dir = Path("kneeboards")
        temp_dir.mkdir(exist_ok=True)
        # Variants of one DCS type share a kneeboard.
        written: dict[str, int] = defaultdict(int)
        for aircraft, pages in self.pages_by_airframe().items():
            aircraft_dir = temp_dir / aircraft.dcs_unit_type.id
            aircraft_dir.mkdir(exist_ok=True)
            for page in pages:
                idx = written[aircraft.dcs_unit_type.id]
                written[aircraft.dcs_unit_type.id] += 1
                page_path = aircraft_dir / f"page{idx:02}.png"
                page.write(page_path)
                self.mission.add_aircraft_kneeboard(aircraft.dcs_unit_type, page_path)
        for type in kneeboards_dir().iterdir():
            if type.is_dir():
                for kneeboard in type.iterdir():
                    self.mission.custom_kneeboards[type.name].append(kneeboard)
            else:
                self.mission.custom_kneeboards[""].append(type)

    def pages_by_airframe(self) -> Dict[AircraftType, List[KneeboardPage]]:
        """Returns a list of kneeboard pages per airframe in the mission.

        Only client flights will be included, but because DCS does not support
        group-specific kneeboard pages, flights (possibly from opposing sides)
        will be able to see the kneeboards of all aircraft of the same type.

        Returns:
            A dict mapping aircraft types to the list of kneeboard pages for
            that aircraft.
        """
        all_flights: Dict[AircraftType, List[KneeboardPage]] = defaultdict(list)
        for flight in self.flights:
            if not flight.client_units:
                continue
            package_flights = [
                f
                for f in self.flights
                if f.package is flight.package and f is not flight
            ]
            all_flights[flight.aircraft_type].extend(
                self.generate_flight_kneeboard(flight, package_flights)
            )
        return all_flights

    def generate_task_page(self, flight: FlightData) -> Optional[KneeboardPage]:
        if flight.flight_type in (FlightType.DEAD, FlightType.SEAD):
            return SeadTaskPage(flight, self.dark_kneeboard)
        elif flight.flight_type is FlightType.STRIKE:
            return StrikeTaskPage(flight, self.dark_kneeboard)
        elif flight.flight_type in (FlightType.RECON, FlightType.BDA):
            return ReconTaskPage(flight, self._pilot_works_camera, self.dark_kneeboard)
        return None

    @property
    def _pilot_works_camera(self) -> bool:
        """See the cameras option of the reckoning plugin."""
        settings = self.game.settings
        if not settings.plugins.get("reckoning", True):
            return False
        return settings.plugins.get("reckoning.cameras") != "Automatic"

    def generate_flight_kneeboard(
        self, flight: FlightData, package_flights: List[FlightData]
    ) -> List[KneeboardPage]:
        """Returns a list of kneeboard pages for the given flight."""

        if flight.aircraft_type.utc_kneeboard:
            zoned_time = self.game.conditions.start_time.replace(
                tzinfo=self.game.theater.timezone
            ).astimezone(datetime.timezone.utc)
        else:
            zoned_time = self.game.conditions.start_time

        pages: List[KneeboardPage] = [
            BriefingPage(
                flight,
                self.game.coalition_for(flight.friendly).bullseye,
                self.game.conditions.weather,
                zoned_time,
                self.dark_kneeboard,
                self.atis,
                hide_route=self.is_shared(flight.aircraft_type),
            ),
            SupportPage(
                flight,
                package_flights,
                self.comms,
                self.awacs,
                self.tankers,
                self.jtacs,
                zoned_time,
                self.dark_kneeboard,
                hide_route=self.is_shared(flight.aircraft_type),
            ),
        ]

        # Only create the notes page if there are notes to show.
        if notes := self.game.notes:
            pages.append(NotesPage(notes, self.dark_kneeboard))

        if self.is_shared(flight.aircraft_type):
            pages.append(SharedTypePage(flight.aircraft_type, self.dark_kneeboard))
            return pages

        if (task_page := self.generate_task_page(flight)) is not None:
            pages.append(task_page)
        if flight.flight_type in CHECKLISTS:
            pages.append(TaskPage(flight, self.dark_kneeboard))
        if self.game.settings.generate_target_kneeboards:
            pages.extend(self.generate_target_pages(flight))
        return pages

    def is_shared(self, aircraft: AircraftType) -> bool:
        """True if the enemy could read what a side knows on this type's kneeboard."""
        if not fog_is_on(self.game):
            return False
        if self.game.settings.dynamic_slots:
            # Anybody can take any aircraft, at the airfields of both sides.
            return True
        sides = {
            f.friendly
            for f in self.flights
            if f.client_units and f.aircraft_type.dcs_id == aircraft.dcs_id
        }
        return len(sides) > 1

    def generate_target_pages(self, flight: FlightData) -> Iterator[KneeboardPage]:
        if flight.flight_type not in WITHOUT_TARGET and (target := Target.of(flight)):
            sites = list(known_sites(flight.squadron.coalition))
            yield TargetPage(flight, target, sites, self.dark_kneeboard)
        bullseye = self.game.coalition_for(flight.friendly).bullseye
        threats = ThreatPage(flight, bullseye, self.dark_kneeboard)
        if threats.threats:
            yield threats
