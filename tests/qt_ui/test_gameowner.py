from __future__ import annotations

import os
import threading
from types import SimpleNamespace
from typing import Any, cast

from PySide6.QtWidgets import QApplication

from qt_ui.gameowner import QtGameOwner


def test_posted_work_runs_on_the_main_thread() -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    application = QApplication.instance() or QApplication([])
    owner = QtGameOwner(cast(Any, SimpleNamespace(game=None)))
    ran: list[int] = []
    poster = threading.Thread(
        target=owner.post, args=(lambda: ran.append(threading.get_ident()),)
    )
    poster.start()
    poster.join()
    assert ran == []
    application.processEvents()
    assert ran == [threading.get_ident()]

    owner.post(lambda: ran.clear())
    # Even from the main thread, work waits its turn.
    assert ran
    application.processEvents()
    assert not ran
