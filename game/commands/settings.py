"""Changing how the open campaign works."""

from __future__ import annotations

from collections.abc import Callable

from game.plugins import LuaPluginManager
from game.settings import Settings
from game.settings.editing import SettingError
from game.viewer import Permission
from pydcs_extensions import BanditClouds
from .command import Command, CommandContext
from .errors import InvalidCommandError

#: Changing these changes what each side knows.
FOG_SETTINGS = (
    "fog_of_war",
    "intel_ageing",
    "intel_lifetime",
    "enemy_strength_visible",
)

MONEY_CHEATS = (25, 50, 100, 200, 500, 1000, -25, -50, -100, -200)


class AdminCommand(Command):
    permission = Permission.ADMINISTER

    @property
    def side(self) -> None:
        return None


class ChangeSettings(AdminCommand):
    def __init__(self, edit: Callable[[Settings], None], description: str) -> None:
        """`edit` changes the settings, or raises SettingError and changes nothing."""
        self.edit = edit
        self.description = description

    def describe(self) -> str:
        return self.description

    def _apply(self, context: CommandContext) -> None:
        game, events = context.game, context.events
        settings = game.settings
        before = dict(settings.__dict__)
        try:
            self.edit(settings)
        except SettingError as ex:
            raise InvalidCommandError(str(ex)) from ex
        # The plugins follow whichever settings were loaded last.
        LuaPluginManager.load_settings(settings)

        def changed(*names: str) -> bool:
            return any(before.get(n) != settings.__dict__[n] for n in names)

        BanditClouds.use(settings.use_bandit_clouds)
        game.compute_unculled_zones(events)
        game.refresh_motorpools(*game.theater.controlpoints, events=events)
        if changed(*FOG_SETTINGS):
            game.refresh_intel(events)
        for coalition in game.coalitions:
            events.update_status(coalition.player)


class CheatMoney(AdminCommand):
    def __init__(self, amount: int) -> None:
        self.amount = amount

    def describe(self) -> str:
        return f"cheat: change Blue's budget by {self.amount}M"

    def _apply(self, context: CommandContext) -> None:
        if self.amount not in MONEY_CHEATS:
            raise InvalidCommandError("That isn't one of the amounts.")
        blue = context.game.blue
        blue.adjust_budget(self.amount)
        context.events.update_status(blue.player)


class ChangeNotes(AdminCommand):
    def __init__(self, notes: str) -> None:
        self.notes = notes

    def describe(self) -> str:
        return "change the campaign notes"

    def _apply(self, context: CommandContext) -> None:
        context.game.notes = self.notes
