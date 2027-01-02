from __future__ import annotations

import itertools
import pickle
from typing import Any

import pytest

from game.campaignloader.squadrondefgenerator import SquadronDefGenerator


def numbered(number: int) -> SquadronDefGenerator:
    faction: Any = None
    generator = SquadronDefGenerator(faction)
    generator.next_number = number
    return generator


def test_saving_keeps_the_next_number() -> None:
    loaded = pickle.loads(pickle.dumps(numbered(4)))
    assert loaded.next_number == 4


@pytest.mark.parametrize("used", [0, 3])
def test_older_saves_continue_counting(used: int) -> None:
    count = itertools.count(1)
    for _ in range(used):
        next(count)
    generator = numbered(1)
    generator.__setstate__({"faction": None, "used_nicknames": set(), "count": count})
    assert generator.next_number == used + 1
    pickle.dumps(generator)
