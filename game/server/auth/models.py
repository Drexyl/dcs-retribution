from __future__ import annotations

from pydantic import BaseModel, Field

from .accounts import MAX_PASSWORD_LENGTH
from game.viewer import AccountId, ROLE_PERMISSIONS, Permission, Role
from .sessions import Session


class SessionJs(BaseModel):
    account: AccountId
    role: Role
    #: "Blue", "Red" or null for the admin.
    side: str | None
    permissions: list[Permission]
    desktop: bool
    viewing_as: AccountId | None

    class Config:
        title = "Session"

    @staticmethod
    def for_session(session: Session) -> SessionJs:
        viewer = session.viewer
        return SessionJs(
            account=session.account,
            role=viewer.role,
            side=None if viewer.side is None else viewer.side.value,
            permissions=sorted(ROLE_PERMISSIONS[viewer.role], key=lambda p: p.value),
            desktop=session.desktop,
            viewing_as=session.viewing_as,
        )


class LoginJs(BaseModel):
    account: str = Field(max_length=40)
    password: str = Field(max_length=MAX_PASSWORD_LENGTH)


class DesktopTokenJs(BaseModel):
    token: str = Field(max_length=100)


class ViewAsJs(BaseModel):
    account: AccountId | None
