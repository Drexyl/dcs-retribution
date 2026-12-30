"""Pictures of units."""

from __future__ import annotations

from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image
from fastapi import APIRouter
from starlette.responses import Response

from game.commands.errors import NotFoundError
from game.dcs.aircrafttype import AircraftType
from game.dcs.unitimages import AIRCRAFT_BANNERS_BASE, aircraft_banner_for

router: APIRouter = APIRouter(prefix="/units")

#: Twice the size they are shown at, for high-resolution screens.
THUMBNAIL_SIZE = (168, 84)


@lru_cache(maxsize=1)
def _banners() -> dict[str, Path]:
    return {p.stem: p for p in AIRCRAFT_BANNERS_BASE.glob("*.jpg")}


def thumbnail_name(unit_type: AircraftType) -> str | None:
    name = aircraft_banner_for(unit_type).stem
    return name if name in _banners() else None


@lru_cache(maxsize=None)
def _thumbnail(name: str) -> bytes:
    with Image.open(_banners()[name]) as banner:
        image = banner.convert("RGB")
    image.thumbnail(THUMBNAIL_SIZE)
    data = BytesIO()
    image.save(data, "JPEG", quality=85)
    return data.getvalue()


@router.get(
    "/aircraft/{name}/thumbnail",
    operation_id="get_aircraft_thumbnail",
    response_class=Response,
)
def aircraft_thumbnail(name: str) -> Response:
    # Only names of known files are used, so this can't be led to any other file.
    if name not in _banners():
        raise NotFoundError("There is no picture of that aircraft.")
    return Response(
        _thumbnail(name),
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=86400"},
    )
