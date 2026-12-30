"""How a side is doing compared with its enemy, in words."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from game.income import Income
from game.theater.player import Player

if TYPE_CHECKING:
    from game import Game


def _pick(own: float, enemy: float, words: tuple[str, str, str, str, str]) -> str:
    ratio = own / enemy
    for limit, word in zip((0.6, 0.8, 1.2, 1.4), words):
        if ratio < limit:
            return word
    return words[-1]


def forces_strength(own: int, enemy: int) -> str:
    if not enemy:
        return "enemy eliminated"
    return _pick(
        own,
        enemy,
        (
            "outnumbered",
            "slightly outnumbered",
            "evenly matched",
            "slight advantage",
            "strong advantage",
        ),
    )


def economic_strength(own: float, enemy: float) -> str:
    if not enemy:
        return "enemy economy ruined"
    return _pick(
        own,
        enemy,
        (
            "strong disadvantage",
            "slight disadvantage",
            "evenly matched",
            "slight advantage",
            "strong advantage",
        ),
    )


@dataclass(frozen=True)
class BalanceOfPower:
    air: str
    ground: str
    economy: str

    @staticmethod
    def for_side(game: Game, player: Player) -> BalanceOfPower:
        economy = economic_strength(
            Income(game, player).total, Income(game, player.opponent).total
        )
        if game.turn == 0 or not game.game_stats.data_per_turn:
            return BalanceOfPower("gathering intel", "gathering intel", economy)
        data = game.game_stats.data_per_turn[-1]
        own, enemy = data.allied_units, data.enemy_units
        if player.is_red:
            own, enemy = enemy, own
        return BalanceOfPower(
            forces_strength(own.aircraft_count, enemy.aircraft_count),
            forces_strength(own.vehicles_count, enemy.vehicles_count),
            economy,
        )
