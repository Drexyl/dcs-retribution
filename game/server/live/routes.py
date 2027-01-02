"""What is happening in the mission that is being flown."""

from weakref import WeakKeyDictionary

from fastapi import APIRouter, Depends
from starlette.responses import Response

from game import Game
from game.campaignhost import CampaignHost
from game.livemission import LivePicture, LiveTracker
from game.server.auth import Viewer, current_viewer
from ..dependencies import GameContext
from .models import LiveMissionJs

router: APIRouter = APIRouter()

#: What was last sent to each viewer. Everybody asks at the same time, every few seconds,
#: and up to 1,500 units take a while.
_sent: WeakKeyDictionary[
    LiveTracker, dict[Viewer, tuple[LivePicture | None, bool, bytes]]
] = WeakKeyDictionary()


@router.get(
    "/live", operation_id="get_live_mission", response_model=LiveMissionJs | None
)
def live_mission(
    game: Game | None = Depends(GameContext.get),
    host: CampaignHost = Depends(GameContext.host),
    viewer: Viewer = Depends(current_viewer),
) -> Response:
    """Null if no mission is being flown, or DCS hasn't sent anything yet."""
    tracker = host.live
    body = b"null"
    if game is not None and tracker is not None:
        sent = _sent.setdefault(tracker, {})
        picture, silent = tracker.picture, tracker.silent
        last = sent.get(viewer)
        if last is not None and last[0] is picture and last[1] == silent:
            body = last[2]
        else:
            mission = LiveMissionJs.for_viewer(tracker, game, viewer)
            if mission is not None:
                body = mission.model_dump_json().encode()
            sent[viewer] = (picture, silent, body)
    return Response(body, media_type="application/json")
