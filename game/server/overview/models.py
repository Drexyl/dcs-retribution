from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from pydantic import BaseModel

from game.balance import BalanceOfPower
from game.income import Income
from game.intel.knowledge import fog_is_on
from game.theater import Player
from game.viewer import Viewer
from game.weather.forecast import Forecast

if TYPE_CHECKING:
    from game import Game
    from game.infos.information import Information


class WindJs(BaseModel):
    level: str
    knots: int
    direction: int

    class Config:
        title = "Wind"


class WeatherJs(BaseModel):
    clouds: str
    rain: str
    fog: str
    #: Such as "day-rain".
    icon: str
    cloud_base_m: int | None
    winds: list[WindJs]

    class Config:
        title = "Weather"


class ReadyJs(BaseModel):
    side: Player
    ready: bool
    #: Whether the AI plans and buys for this side.
    plans_automatically: bool

    class Config:
        title = "SideReady"


class OverviewJs(BaseModel):
    """The status cards, from one side's point of view."""

    campaign: str | None
    #: Whose point of view this is. The admin sees Blue's.
    side: Player
    player_faction: str
    enemy_faction: str
    turn: int
    #: The time in the simulation, in the theater's own time zone.
    time: datetime
    time_of_day: str
    weather: WeatherJs
    budget: float
    income: float
    air_superiority: str
    front_line: str
    economy: str
    #: Whether the sides this viewer belongs to have finished planning.
    ready: list[ReadyJs]
    #: Planning is closed because the mission is being flown.
    in_mission: bool
    #: Why nothing can be changed now, or null.
    locked: str | None
    fog_of_war: bool
    #: Whose intelligence is shown, or null if nothing is hidden.
    intel_side: Player | None
    #: Changes when there are new messages to fetch.
    message_count: int

    class Config:
        title = "Overview"

    @staticmethod
    def for_viewer(
        game: Game,
        viewer: Viewer,
        now: datetime,
        in_mission: bool,
        locked: str | None,
    ) -> OverviewJs:
        side = Player.BLUE if viewer.side is None else viewer.side
        coalition = game.coalition_for(side)
        forecast = Forecast.for_conditions(game.conditions)
        balance = BalanceOfPower.as_seen_by(game, side, viewer)
        clouds = game.conditions.weather.clouds
        return OverviewJs(
            campaign=game.campaign_name,
            side=side,
            player_faction=coalition.faction.name,
            enemy_faction=coalition.opponent.faction.name,
            turn=game.turn,
            time=now,
            time_of_day=game.conditions.time_of_day.value,
            weather=WeatherJs(
                clouds=forecast.clouds,
                rain=forecast.rain,
                fog=forecast.fog,
                icon=forecast.icon,
                cloud_base_m=None if clouds is None else int(clouds.base),
                winds=[
                    WindJs(level=w.level, knots=w.knots, direction=w.direction)
                    for w in forecast.winds
                ],
            ),
            budget=round(coalition.budget, 2),
            income=round(Income(game, side).total, 2),
            air_superiority=balance.air,
            front_line=balance.ground,
            economy=balance.economy,
            ready=[
                ReadyJs(
                    side=c.player,
                    ready=c.is_ready,
                    plans_automatically=c.plans_automatically,
                )
                for c in (game.blue, game.red)
                if viewer.on_side(c.player)
            ],
            in_mission=in_mission,
            locked=locked,
            fog_of_war=fog_is_on(game),
            intel_side=viewer.intel_side,
            message_count=len(MessageJs.visible(game, viewer)),
        )


class MessageJs(BaseModel):
    title: str
    text: str
    turn: int
    time: datetime | None

    class Config:
        title = "Message"

    @staticmethod
    def visible(game: Game, viewer: Viewer) -> list[Information]:
        return [
            i
            for i in list(game.informations)
            if viewer.on_side(i.side) or i.side is Player.NEUTRAL
        ]

    @staticmethod
    def for_information(info: Information, viewer: Viewer) -> MessageJs:
        title, text = info.title, info.text
        if viewer.side is Player.RED and info.for_red is not None:
            title, text = info.for_red
        return MessageJs(title=title, text=text, turn=info.turn, time=info.timestamp)

    @staticmethod
    def latest(game: Game, viewer: Viewer, limit: int) -> list[MessageJs]:
        """Returns the newest messages first."""
        newest = MessageJs.visible(game, viewer)[-limit:][::-1]
        return [MessageJs.for_information(i, viewer) for i in newest]
