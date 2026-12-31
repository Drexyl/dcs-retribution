from __future__ import annotations

from typing import Protocol


class Installation(Protocol):
    """The preferences of the PC that runs the app. See qt_ui.liberation_install."""

    def get_saved_game_dir(self) -> str: ...

    def get_dcs_install_directory(self) -> str: ...

    def prefer_liberation_payloads(self) -> bool: ...

    def setup_preferences_on_every_start(self) -> bool: ...

    def server_port(self) -> int: ...

    def setup(
        self,
        saved_game_dir: str,
        install_dir: str,
        prefer_liberation_payloads: bool,
        setup_preferences_on_every_start: bool,
        port: int,
    ) -> None: ...

    def setup_last_save_file(self, last_save_file: str) -> None: ...

    def save_config(self) -> None: ...
