from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from ..listener import is_desktop_listener
from .context import AuthContext
from .dependencies import (
    client_address,
    cookie_name,
    current_session,
    is_secure,
    session_for,
)
from .models import DesktopTokenJs, LoginJs, SessionJs, ViewAsJs
from .sessions import Session

router: APIRouter = APIRouter(prefix="/session")


def _set_cookie(request: Request, response: Response, token: str) -> None:
    # No max-age: the cookie goes when the browser closes, and the server ends the
    # session after 12 hours regardless.
    response.set_cookie(
        cookie_name(request),
        token,
        path="/",
        httponly=True,
        samesite="strict",
        secure=is_secure(request),
    )


@router.get("", operation_id="get_session", response_model=SessionJs | None)
def get_session(request: Request) -> SessionJs | None:
    session = session_for(request)
    return None if session is None else SessionJs.for_session(session)


@router.post("/login", operation_id="login", response_model=SessionJs)
def login(credentials: LoginJs, request: Request, response: Response) -> SessionJs:
    auth = AuthContext.get()
    address = client_address(request)
    ticket = auth.limiter.begin_attempt(address, credentials.account)
    if isinstance(ticket, int):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed sign-ins. Try again later.",
            headers={"Retry-After": str(ticket)},
        )
    generation = auth.accounts.generation
    account = auth.accounts.verify(credentials.account, credentials.password)
    if account is None:
        auth.audit.record("sign in", credentials.account, address, False)
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, detail="Wrong account or password."
        )
    auth.limiter.succeeded(ticket)
    if (old := session_for(request)) is not None:
        auth.sessions.revoke(old)
    token, session = auth.sessions.create(account)
    if auth.accounts.generation != generation:
        # A password changed while we were checking this one, perhaps this very one.
        auth.sessions.revoke(session)
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, detail="Accounts just changed. Try again."
        )
    auth.audit.record("sign in", account.value, address, True, session.label)
    _set_cookie(request, response, token)
    return SessionJs.for_session(session)


@router.post("/desktop", operation_id="redeem_desktop_token", response_model=SessionJs)
def redeem_desktop_token(
    body: DesktopTokenJs, request: Request, response: Response
) -> SessionJs:
    auth = AuthContext.get()
    if not is_desktop_listener(request):
        # Not logged, or strangers could push everything else out of the log.
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Invalid token.")
    redeemed = auth.sessions.redeem_desktop_token(body.token)
    if redeemed is None:
        auth.audit.record("desktop sign in", "admin", client_address(request), False)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Invalid token.")
    token, session = redeemed
    _set_cookie(request, response, token)
    return SessionJs.for_session(session)


@router.post(
    "/logout",
    operation_id="logout",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def logout(
    request: Request, response: Response, session: Session = Depends(current_session)
) -> None:
    auth = AuthContext.get()
    auth.sessions.revoke(session)
    auth.audit.record(
        "sign out", session.account.value, client_address(request), True, session.label
    )
    response.delete_cookie(
        cookie_name(request),
        path="/",
        httponly=True,
        samesite="strict",
        secure=is_secure(request),
    )


@router.post("/view-as", operation_id="view_as", response_model=SessionJs)
def view_as(body: ViewAsJs, session: Session = Depends(current_session)) -> SessionJs:
    AuthContext.get().sessions.view_as(session, body.account)
    return SessionJs.for_session(session)
