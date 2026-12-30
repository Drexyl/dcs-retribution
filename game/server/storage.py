"""Files belonging to the web server, kept beside the user's preferences.

Nothing here is ever written to a save, a mission or the log.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import tempfile
import time
from pathlib import Path
from threading import RLock
from typing import Any

# Windows refuses to replace a file while anything has it open, including us.
_lock = RLock()
REPLACE_ATTEMPTS = 40


def default_data_dir() -> Path:
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA")
        root = Path(base) if base else Path.home() / "AppData" / "Local"
    else:
        base = os.environ.get("XDG_DATA_HOME")
        root = Path(base) if base else Path.home() / ".local" / "share"
    # Shares the folder qt_ui.liberation_install uses for the preferences file.
    return root / "DCSRetribution" / "server"


def write_private(path: Path, data: bytes) -> None:
    """Atomically writes a file only the current user can read.

    On Windows the per-user AppData folder's own permissions provide the privacy;
    elsewhere mkstemp creates the file with mode 0600.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(handle, "wb") as temp:
            temp.write(data)
            temp.flush()
            os.fsync(temp.fileno())
        _replace(temp_name, path)
    except BaseException:
        Path(temp_name).unlink(missing_ok=True)
        raise


def _replace(temp_name: str, path: Path) -> None:
    for attempt in range(REPLACE_ATTEMPTS):
        try:
            with _lock:
                os.replace(temp_name, path)
            return
        except PermissionError:
            # Perhaps a virus scanner is looking at it.
            if attempt == REPLACE_ATTEMPTS - 1:
                raise
            time.sleep(0.025)


def read_private(path: Path) -> bytes:
    with _lock:
        return path.read_bytes()


def write_json(path: Path, data: Any) -> None:
    write_private(path, json.dumps(data, indent=2).encode("utf-8"))


def read_json(path: Path) -> dict[str, Any]:
    """Reads a JSON object, or an empty one if the file is missing or damaged."""
    try:
        data = json.loads(read_private(path))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        logging.exception("Could not read %s; using defaults", path)
        return {}
    if not isinstance(data, dict):
        logging.error("%s is not a JSON object; using defaults", path)
        return {}
    return data
