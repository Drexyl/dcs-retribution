"""Changes that ignore the rules, for the admin, if the campaign allows them."""

from __future__ import annotations

from abc import abstractmethod
from uuid import UUID

from game.sim.missionresultsprocessor import MissionResultsProcessor
from game.theater import ControlPoint, Player
from game.viewer import Permission
from .command import Command, CommandContext
from .errors import InvalidCommandError


class CheatCommand(Command):
    permission = Permission.ADMINISTER
    #: The setting that allows it.
    setting: str

    def __init__(self, control_point: ControlPoint) -> None:
        self.control_point = control_point

    @property
    def side(self) -> Player:
        return self.control_point.captured

    @property
    def target_id(self) -> UUID:
        return self.control_point.id

    def _apply(self, context: CommandContext) -> None:
        if not getattr(context.game.settings, self.setting):
            raise InvalidCommandError("This cheat is off in the campaign's settings.")
        self._cheat(context)

    @abstractmethod
    def _cheat(self, context: CommandContext) -> None: ...


class ToggleRunwayDamage(CheatCommand):
    setting = "enable_runway_state_cheat"

    def describe(self) -> str:
        return f"CHEAT: toggle the runway damage at {self.control_point}"

    def _cheat(self, context: CommandContext) -> None:
        cp = self.control_point
        if not cp.runway_is_destroyable:
            raise InvalidCommandError(f"{cp} has no runway to damage.")
        if cp.runway_can_be_repaired:
            cp.runway_status.repair()
        else:
            cp.runway_status.damage()
        context.events.update_control_point(cp)


class CaptureBase(CheatCommand):
    """Hands a base to the other side, or sinks or raises a fleet."""

    setting = "enable_base_capture_cheat"

    def describe(self) -> str:
        return f"CHEAT: capture {self.control_point}"

    def _cheat(self, context: CommandContext) -> None:
        cp, game, events = self.control_point, context.game, context.events
        if cp.is_fleet:
            for tgo in cp.ground_objects:
                if tgo.is_naval_control_point:
                    sink = tgo.alive_unit_count > 0
                    for unit in list(tgo.units):
                        if sink:
                            unit.kill(events)
                        else:
                            unit.revive(events)
        else:
            new_owner = cp.captured.opponent
            if new_owner.is_neutral:
                raise InvalidCommandError(f"{cp} belongs to nobody.")
            try:
                cp.capture(game, events, for_player=new_owner)
            except RuntimeError as ex:
                raise InvalidCommandError(f"{cp} can't be captured.") from ex
            MissionResultsProcessor(game).redeploy_units(cp)
        # Missions planned against it no longer make sense, so both sides plan again.
        game.initialize_turn(events)
        events.update_control_point(cp)
        events.begin_new_turn()


class MoveFrontLine(CheatCommand):
    setting = "enable_frontline_cheats"
    AMOUNT = 0.2

    def __init__(
        self, control_point: ControlPoint, enemy: ControlPoint, advance: bool
    ) -> None:
        super().__init__(control_point)
        self.enemy = enemy
        self.advance = advance

    def describe(self) -> str:
        verb = "advance" if self.advance else "retreat"
        return f"CHEAT: {verb} from {self.control_point} against {self.enemy}"

    def _cheat(self, context: CommandContext) -> None:
        cp, enemy = self.control_point, self.enemy
        if enemy not in cp.front_lines:
            raise InvalidCommandError(f"{cp} has no front line with {enemy}.")
        amount = self.AMOUNT if self.advance else -self.AMOUNT
        cp.base.affect_strength(amount)
        enemy.base.affect_strength(-amount)
        front_line = cp.front_line_with(enemy)
        front_line.update_position()
        context.events.update_front_line(front_line)
        context.game.initialize_turn(context.events)
        context.events.begin_new_turn()
