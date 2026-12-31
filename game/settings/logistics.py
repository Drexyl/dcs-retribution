from enum import Enum, unique


@unique
class LogisticsLevel(Enum):
    #: Bases never run out of anything.
    OFF = "off"
    #: Bases have fuel and munitions, in tonnes.
    SIMPLE = "simple"
    #: Guided weapons are also counted one by one, and DCS limits the fuel.
    FULL = "full"
