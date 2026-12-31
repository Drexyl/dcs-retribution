"""Runs the campaign on Qt's main thread."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject, Qt, Signal

from game.campaignhost import CampaignHost, Installation


class _Poster(QObject):
    """Create it on the main thread, which is where the work will run."""

    _posted = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        # Queued, so work always waits for the main thread's event loop.
        self._posted.connect(self._run, Qt.ConnectionType.QueuedConnection)

    def _run(self, work: Callable[[], None]) -> None:
        work()

    def post(self, work: Callable[[], None]) -> None:
        self._posted.emit(work)


class QtCampaignHost(CampaignHost):
    def __init__(
        self,
        installation: Installation,
        on_campaign_changed: Callable[[], None] = lambda: None,
    ) -> None:
        super().__init__(installation)
        self._poster = _Poster()
        self._on_campaign_changed = on_campaign_changed

    def post(self, work: Callable[[], None]) -> None:
        self._poster.post(work)

    def campaign_changed(self) -> None:
        self._on_campaign_changed()
