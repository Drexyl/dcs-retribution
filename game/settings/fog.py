from enum import Enum, unique


@unique
class FogOfWar(Enum):
    #: Both sides know everything.
    OFF = "off"
    #: A site is either known completely or not at all.
    SIMPLE = "simple"
    #: Knowledge is graded, and gets worse with age at different rates.
    FULL = "full"


@unique
class IntelAgeing(Enum):
    SLOW = 2.0
    NORMAL = 1.0
    FAST = 0.5
