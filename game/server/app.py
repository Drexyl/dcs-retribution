from __future__ import annotations

import mimetypes
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Receive, Scope, Send
from starlette.requests import HTTPConnection

from game.commands.errors import CommandError
from . import (
    admin,
    airwing,
    ato,
    bases,
    campaignsettings,
    controlpoints,
    debuggeometries,
    downedpilots,
    eventstream,
    factions,
    flights,
    frontlines,
    game,
    host,
    iadsnetwork,
    live,
    mapzones,
    navmesh,
    newgame,
    overview,
    planning,
    qt,
    reports,
    sites,
    supplyroutes,
    tgos,
    transfers,
    units,
    waypoints,
)
from .auth import routes as auth_routes
from .auth.dependencies import enforce_policy, session_for
from .commands import command_error_handler
from .settings import ServerSettings

CLIENT_DIRECTORY = Path("client/build")

# Windows takes these from the registry, where other programs sometimes break them, and
# browsers refuse to run scripts served with the wrong type.
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("application/json", ".json")
mimetypes.add_type("image/svg+xml", ".svg")


class SignedInOnly:
    """Turns strangers away before their request body is read or parsed.

    enforce_policy makes the detailed decision once the route is known.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            # Mounted at /api, so the full path includes that prefix.
            path = scope["path"].removeprefix("/api")
            is_session_route = path == "/session" or path.startswith("/session/")
            if not is_session_route and session_for(HTTPConnection(scope)) is None:
                response = JSONResponse({"detail": "Sign in first."}, 401)
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


class ClientFiles(StaticFiles):
    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "websocket":
            await receive()
            await send({"type": "websocket.close", "code": 1008})
            return
        await super().__call__(scope, receive, send)

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        # File names under static/ contain a hash of their contents. Everything else
        # must be checked each time, or an update would keep showing the old client.
        hashed = path.replace("\\", "/").startswith("static/")
        response.headers["Cache-Control"] = (
            "public, max-age=31536000, immutable" if hashed else "no-cache"
        )
        return response


async def validation_error_handler(request: Request, error: Exception) -> JSONResponse:
    """Reports bad input without FastAPI's default echo of it.

    The input can be a password or a private key.
    """
    assert isinstance(error, RequestValidationError)
    return JSONResponse(
        {
            "detail": [
                {"loc": e["loc"], "msg": e["msg"], "type": e["type"]}
                for e in error.errors()
            ]
        },
        422,
    )


def create_api() -> FastAPI:
    # The schema is only needed to regenerate the client during development.
    schema = "/openapi.json" if ServerSettings.get().cors_allow_debug_server else None
    api = FastAPI(
        dependencies=[Depends(enforce_policy)],
        openapi_url=schema,
        docs_url=None,
        redoc_url=None,
    )
    for module in (
        auth_routes,
        admin,
        airwing,
        ato,
        bases,
        campaignsettings,
        controlpoints,
        debuggeometries,
        downedpilots,
        eventstream,
        factions,
        flights,
        frontlines,
        game,
        host,
        iadsnetwork,
        live,
        mapzones,
        navmesh,
        newgame,
        overview,
        planning,
        qt,
        reports,
        sites,
        supplyroutes,
        tgos,
        transfers,
        units,
        waypoints,
    ):
        api.include_router(module.router)
    api.add_exception_handler(CommandError, command_error_handler)
    api.add_exception_handler(RequestValidationError, validation_error_handler)
    api.add_middleware(SignedInOnly)
    return api


api = create_api()

app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
app.mount("/api", api)
# check_dir is off so that the app still starts in a source checkout with no client.
app.mount("/", ClientFiles(directory=CLIENT_DIRECTORY, html=True, check_dir=False))
