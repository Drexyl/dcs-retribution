from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.encoders import jsonable_encoder

from ..auth.context import AuthContext
from ..auth.dependencies import WS_SIGNED_OUT, session_for
from ..auth.sessions import Session
from .eventstream import EventStream, PublishedEvents, Subscription
from .models import GameUpdateEventsJs
from .. import GameContext

router: APIRouter = APIRouter()

#: How often to notice a session that ran out while nothing was happening.
SESSION_CHECK_SECONDS = 30.0
#: A client that can't take one message in this time is gone.
SEND_TIMEOUT_SECONDS = 30.0
CLOSE_TIMEOUT_SECONDS = 5.0
#: "Try again later": the client should reconnect and reload.
WS_RECONNECT = 1013


def payload_for(published: PublishedEvents, session: Session) -> Any:
    viewer = session.viewer
    key = (viewer, session.desktop)
    if key not in published.payloads:
        published.payloads[key] = jsonable_encoder(
            GameUpdateEventsJs.from_events(
                published.events, GameContext.get(), viewer, session.desktop
            )
        )
    return published.payloads[key]


async def _send_events(
    websocket: WebSocket, session: Session, subscription: Subscription
) -> int:
    """Sends events until the connection should end, returning the close code."""
    sessions = AuthContext.get().sessions
    while True:
        try:
            published = await asyncio.wait_for(
                subscription.next(), SESSION_CHECK_SECONDS
            )
        except asyncio.TimeoutError:
            if sessions.is_live(session):
                continue
            return WS_SIGNED_OUT
        if not sessions.is_live(session):
            return WS_SIGNED_OUT
        if published is None:
            return WS_RECONNECT
        payload = payload_for(published, session)
        if not any(payload.values()):
            # Nothing this viewer may see. Even an empty message would tell them that
            # the other side just did something.
            continue
        await asyncio.wait_for(websocket.send_json(payload), SEND_TIMEOUT_SECONDS)


async def _wait_for_disconnect(websocket: WebSocket) -> None:
    while (await websocket.receive())["type"] != "websocket.disconnect":
        pass


@router.websocket("/eventstream")
async def event_stream(websocket: WebSocket) -> None:
    session = session_for(websocket)
    if session is None:
        await websocket.close(WS_SIGNED_OUT)
        return

    with EventStream.subscribe() as subscription:

        def on_session_changed(changed: Session) -> None:
            if changed is session:
                subscription.close()

        sessions = AuthContext.get().sessions
        with sessions.listening(on_session_changed):
            await websocket.accept()
            sender = asyncio.create_task(_send_events(websocket, session, subscription))
            receiver = asyncio.create_task(_wait_for_disconnect(websocket))
            try:
                await asyncio.wait(
                    {sender, receiver}, return_when=asyncio.FIRST_COMPLETED
                )
                if receiver.done():
                    return
                try:
                    code = sender.result()
                except WebSocketDisconnect:
                    return
                except asyncio.TimeoutError:
                    code = WS_RECONNECT
                except Exception:
                    # The client reloads everything when it reconnects, so nothing is
                    # lost by skipping an event that couldn't be described.
                    logging.exception("Could not send campaign events")
                    code = WS_RECONNECT
                try:
                    await asyncio.wait_for(websocket.close(code), CLOSE_TIMEOUT_SECONDS)
                except (asyncio.TimeoutError, RuntimeError, WebSocketDisconnect):
                    logging.info("A browser stopped responding")
            finally:
                sender.cancel()
                receiver.cancel()
                # Not gather, which swaps a cancellation that arrives meanwhile for one
                # of its own, so that whoever cancelled this doesn't recognize it.
                await asyncio.wait({sender, receiver})
                for task in (sender, receiver):
                    if not task.cancelled():
                        # Without this, asyncio logs errors that don't matter any more.
                        task.exception()
