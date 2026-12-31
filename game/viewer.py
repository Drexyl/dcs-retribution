"""Who can use the web interface and what each of them may do."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from game.theater.player import Player


class Permission(Enum):
    #: See the map, the briefing and the viewer's own side's ATO.
    VIEW = "view"
    #: Create and edit packages, flights and waypoints.
    PLAN_MISSIONS = "plan_missions"
    #: Everything else a side decides: money, transfers, stances, fleet movement.
    COMMAND_SIDE = "command_side"
    #: Declare that a side has finished planning its turn.
    MARK_READY = "mark_ready"
    #: Settings, saves, turn processing, accounts and network access.
    ADMINISTER = "administer"


class Role(Enum):
    ADMIN = "admin"
    COMMANDER = "commander"
    GENERAL = "general"
    OFFICER = "officer"


ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.ADMIN: frozenset(Permission),
    Role.COMMANDER: frozenset(
        {
            Permission.VIEW,
            Permission.PLAN_MISSIONS,
            Permission.COMMAND_SIDE,
            Permission.MARK_READY,
        }
    ),
    Role.GENERAL: frozenset({Permission.VIEW, Permission.PLAN_MISSIONS}),
    Role.OFFICER: frozenset({Permission.VIEW}),
}


class AccountId(Enum):
    ADMIN = "admin"
    BLUE_COMMANDER = "blue-commander"
    BLUE_GENERAL = "blue-general"
    BLUE_OFFICER = "blue-officer"
    RED_COMMANDER = "red-commander"
    RED_GENERAL = "red-general"
    RED_OFFICER = "red-officer"


class AdminPicture:
    """Whose intelligence the admin is shown.

    The admin is usually also a player, so by default they get the same picture as
    their own side. It isn't saved, so nobody finds everything revealed after a
    restart.
    """

    side: Player | None = Player.BLUE


@dataclass(frozen=True)
class Viewer:
    """The identity that data is filtered for and commands are checked against."""

    account: AccountId
    role: Role
    #: The side this viewer belongs to, or None for the admin, who belongs to both.
    side: Player | None

    @property
    def is_admin(self) -> bool:
        return self.role is Role.ADMIN

    @property
    def intel_side(self) -> Player | None:
        """The side whose knowledge of its enemy applies, or None to hide nothing."""
        return AdminPicture.side if self.is_admin else self.side

    def has(self, permission: Permission) -> bool:
        return permission in ROLE_PERMISSIONS[self.role]

    def on_side(self, side: Player | None) -> bool:
        """True if the viewer belongs to the given side.

        Neutral (and unknown) ownership belongs to nobody but the admin.
        """
        return self.is_admin or (side is not None and side is self.side)

    def may(self, permission: Permission, side: Player | None) -> bool:
        return self.has(permission) and self.on_side(side)


VIEWERS: dict[AccountId, Viewer] = {
    AccountId.ADMIN: Viewer(AccountId.ADMIN, Role.ADMIN, None),
    AccountId.BLUE_COMMANDER: Viewer(
        AccountId.BLUE_COMMANDER, Role.COMMANDER, Player.BLUE
    ),
    AccountId.BLUE_GENERAL: Viewer(AccountId.BLUE_GENERAL, Role.GENERAL, Player.BLUE),
    AccountId.BLUE_OFFICER: Viewer(AccountId.BLUE_OFFICER, Role.OFFICER, Player.BLUE),
    AccountId.RED_COMMANDER: Viewer(
        AccountId.RED_COMMANDER, Role.COMMANDER, Player.RED
    ),
    AccountId.RED_GENERAL: Viewer(AccountId.RED_GENERAL, Role.GENERAL, Player.RED),
    AccountId.RED_OFFICER: Viewer(AccountId.RED_OFFICER, Role.OFFICER, Player.RED),
}

#: The person at the PC running the app.
ADMIN_VIEWER = VIEWERS[AccountId.ADMIN]
