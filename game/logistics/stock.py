"""What a base, a convoy or an aircraft's hold contains."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

#: Anything lighter doesn't matter. In tonnes.
NEGLIGIBLE = 0.01


@dataclass
class Stock:
    """Amounts are in tonnes, and guided weapons are counted.

    A Stock can be negative while it is used for the difference between two others.
    """

    fuel: float = 0.0
    #: Bombs, rockets, shells and missiles that aren't counted one by one.
    munitions: float = 0.0
    #: By the name that arsenal.py gives them.
    weapons: dict[str, int] = field(default_factory=dict)

    @property
    def weight(self) -> float:
        from .arsenal import weapon_weight

        weapons = sum(weapon_weight(n) * count for n, count in self.weapons.items())
        return self.fuel + self.munitions + weapons

    @property
    def is_empty(self) -> bool:
        return (
            self.fuel < NEGLIGIBLE
            and self.munitions < NEGLIGIBLE
            and not any(count > 0 for count in self.weapons.values())
        )

    def __str__(self) -> str:
        amounts = [
            f"{tonnes:.0f} t {name}"
            for tonnes, name in ((self.fuel, "fuel"), (self.munitions, "munitions"))
            if tonnes >= 0.5
        ]
        amounts += [f"{n} x {name}" for name, n in sorted(self.weapons.items()) if n]
        return ", ".join(amounts) or "nothing"

    def _combined(self, other: Stock, f: Callable[[float, float], float]) -> Stock:
        return Stock(
            f(self.fuel, other.fuel),
            f(self.munitions, other.munitions),
            {
                name: int(f(self.weapons.get(name, 0), other.weapons.get(name, 0)))
                for name in {**self.weapons, **other.weapons}
            },
        )

    def __add__(self, other: Stock) -> Stock:
        return self._combined(other, lambda a, b: a + b)

    def __sub__(self, other: Stock) -> Stock:
        return self._combined(other, lambda a, b: a - b)

    def at_most(self, other: Stock) -> Stock:
        return self._combined(other, min)

    def at_least_zero(self) -> Stock:
        return self._combined(Stock(), max)

    def scaled(self, factor: float) -> Stock:
        """Part of it. Weapons are rounded to the nearest one."""
        return Stock(
            self.fuel * factor,
            self.munitions * factor,
            {name: int(count * factor + 0.5) for name, count in self.weapons.items()},
        )

    def part(self, share: float) -> Stock:
        """Like scaled, but the number of weapons of all kinds together is right."""
        exact = {name: count * share for name, count in self.weapons.items()}
        weapons = {name: int(count) for name, count in exact.items()}
        missing = int(sum(exact.values()) + 0.5) - sum(weapons.values())
        by_rest = sorted(exact, key=lambda n: (weapons[n] - exact[n], n))
        for name in by_rest[: max(0, missing)]:
            weapons[name] += 1
        return Stock(self.fuel * share, self.munitions * share, weapons)

    def add(self, other: Stock) -> None:
        listed = {n: count for n, count in other.weapons.items() if count}
        self._become(self + Stock(other.fuel, other.munitions, listed))

    def remove(self, other: Stock) -> Stock:
        """Takes as much of the other as there is, and returns that."""
        taken = self.at_least_zero().at_most(other).at_least_zero()
        self._become((self - taken).at_least_zero())
        return taken

    def limit(self, most: Stock) -> None:
        self._become(self.at_most(most))

    def _become(self, other: Stock) -> None:
        self.fuel, self.munitions = other.fuel, other.munitions
        # Kept at zero: an unlisted weapon is one that isn't counted.
        self.weapons = other.weapons
