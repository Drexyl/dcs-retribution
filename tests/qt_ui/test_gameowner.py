from __future__ import annotations

import os
import threading

from PySide6.QtWidgets import QApplication

from game.campaignhost import Installation
from qt_ui import liberation_install
from qt_ui.gameowner import QtCampaignHost


def test_posted_work_runs_on_the_main_thread() -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    application = QApplication.instance() or QApplication([])
    installation: Installation = liberation_install
    owner = QtCampaignHost(installation)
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
