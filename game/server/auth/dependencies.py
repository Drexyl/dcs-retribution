"""FastAPI dependencies that identify the caller and enforce the access policy."""

from __future__ import annotations

from fastapi import Depends, HTTPException, WebSocketException, status
from starlette.requests import HTTPConnection

from .context import AuthContext
from .policy import POLICY
from game.viewer import Viewer
from .sessions import Session

SESSION_COOKIE = "reckoning_session"
#: The __Host- prefix makes browsers refuse the cookie unless it came over HTTPS.
SECURE_SESSION_COOKIE = "__Host-reckoning_session"

#: Websocket close code telling the client to ask for the sign-in page.
WS_SIGNED_OUT = 4401


def is_secure(connection: HTTPConnection) -> bool:
    return connection.url.scheme in ("https", "wss")


def cookie_name(connection: HTTPConnection) -> str:
    return SECURE_SESSION_COOKIE if is_secure(connection) else SESSION_COOKIE


def client_address(connection: HTTPConnection) -> str:
    return connection.client.host if connection.client else "unknown"


def session_for(connection: HTTPConnection) -> Session | None:
    return AuthContext.get().sessions.get(
        connection.cookies.get(cookie_name(connection))
    )


def operation_id(route: object) -> str | None:
    return getattr(route, "operation_id", None) or getattr(route, "name", None)


async def enforce_policy(connection: HTTPConnection) -> None:
    """Applied to every API route. Refuses anything the policy doesn't allow."""
    operation = operation_id(connection.scope.get("route"))
    access = POLICY.get(operation) if operation is not None else None
    session = session_for(connection)
    if access is not None and access.allows(session):
        return

    signed_out = session is None
    if connection.scope["type"] == "websocket":
        raise WebSocketException(
            WS_SIGNED_OUT if signed_out else status.WS_1008_POLICY_VIOLATION
        )
    if session is not None:
        AuthContext.get().audit.record(
            "request",
            session.account.value,
            client_address(connection),
            False,
            str(operation),
        )
    raise HTTPException(
        status.HTTP_401_UNAUTHORIZED if signed_out else status.HTTP_403_FORBIDDEN,
        detail=(
            "Sign in first." if signed_out else "Your account isn't allowed to do that."
        ),
    )


async def current_session(connection: HTTPConnection) -> Session:
    session = session_for(connection)
    if session is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Sign in first.")
    return session


async def current_viewer(session: Session = Depends(current_session)) -> Viewer:
    return session.viewer
