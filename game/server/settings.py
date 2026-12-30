from __future__ import annotations

from functools import lru_cache
from typing import Optional

from pydantic_settings import BaseSettings


class ServerSettings(BaseSettings):
    """Settings controlling server behavior.

    The values listed here will be automatically modified based on the environment. e.g.
    running with CORS_ALLOW_DEBUG_SERVER=true will allow the React development server.

    https://fastapi.tiangolo.com/advanced/settings
    """

    # The private connection used by the Qt window. Only loopback addresses are accepted.
    # Other machines connect through the listener in network.py, set up in the app.
    server_bind_address: str = "::1"

    # This (and the address) will be passed the the front end as a query parameter.
    server_port: int = 16880

    # Enable for client development: allows http://localhost:3000 and publishes the API
    # schema at /api/openapi.json.
    cors_allow_debug_server: bool = False

    class Config:
        env_file = "serverconfig.env"

    @classmethod
    @lru_cache
    def get(cls, port: Optional[int] = server_port) -> ServerSettings:
        return cls(server_port=port)
