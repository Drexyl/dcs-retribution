"""Pictures of units."""

from __future__ import annotations

import re
from enum import Enum
from functools import lru_cache
from html import unescape
from io import BytesIO
from pathlib import Path

from PIL import Image
from fastapi import APIRouter
from pydantic import BaseModel
from starlette.responses import Response

from game.commands.errors import NotFoundError
from game.dcs.aircrafttype import AircraftType
from game.dcs.unitimages import (
    AIRCRAFT_BANNERS_BASE,
    aircraft_banner_for,
    banner_path_for,
)
from game.dcs.groundunittype import GroundUnitType

router: APIRouter = APIRouter(prefix="/units")

#: Twice the size they are shown at, for high-resolution screens.
THUMBNAIL_SIZE = (168, 84)


AIRCRAFT_ICONS = Path("resources/ui/units/aircrafts/icons")


@lru_cache(maxsize=1)
def _pictures() -> dict[str, Path]:
    """Banners, and small icons for the aircraft that have no banner."""
    icons = {p.stem.removesuffix("_24"): p for p in AIRCRAFT_ICONS.glob("*_24.jpg")}
    return icons | {p.stem: p for p in AIRCRAFT_BANNERS_BASE.glob("*.jpg")}


def thumbnail_name(unit_type: AircraftType) -> str | None:
    name = aircraft_banner_for(unit_type).stem
    return name if name in _pictures() else None


@lru_cache(maxsize=None)
def _thumbnail(name: str) -> bytes:
    with Image.open(_pictures()[name]) as picture:
        image = picture.convert("RGB")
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
    if name not in _pictures():
        raise NotFoundError("There is no picture of that aircraft.")
    return Response(
        _thumbnail(name),
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=86400"},
    )


BUILDING_PICTURES = Path("resources/ui/units/buildings")


@lru_cache(maxsize=1)
def _building_pictures() -> frozenset[str]:
    return frozenset(p.stem for p in BUILDING_PICTURES.glob("*.png"))


def building_picture(icon: str, alive: bool) -> str | None:
    if not alive:
        return "dead"
    return icon if icon != "missing" and icon in _building_pictures() else None


@router.get(
    "/buildings/{name}/picture",
    operation_id="get_building_picture",
    response_class=Response,
)
def get_building_picture(name: str) -> Response:
    if name not in _building_pictures():
        raise NotFoundError("There is no picture of that building.")
    return Response(
        (BUILDING_PICTURES / f"{name}.png").read_bytes(),
        media_type="image/png",
        headers={"Cache-Control": "private, max-age=86400"},
    )


class UnitKind(Enum):
    AIRCRAFT = "aircraft"
    GROUND_UNIT = "ground-unit"


class UnitInfoJs(BaseModel):
    """What the encyclopedia says, which is no secret."""

    name: str
    manufacturer: str
    country: str
    role: str
    introduced: str
    price: float
    #: What aircraft can be sent to do.
    tasks: list[str]
    description: str
    has_banner: bool

    class Config:
        title = "UnitInfo"


def find_unit_type(kind: UnitKind, name: str) -> AircraftType | GroundUnitType:
    try:
        if kind is UnitKind.AIRCRAFT:
            return AircraftType.named(name)
        return GroundUnitType.named(name)
    except KeyError:
        raise NotFoundError("There is no such unit.")


# The names of some units have slashes in them, so they can't be part of the path.
@router.get("/info", operation_id="get_unit_info", response_model=UnitInfoJs)
def get_unit_info(kind: UnitKind, name: str) -> UnitInfoJs:
    unit = find_unit_type(kind, name)
    return UnitInfoJs(
        name=unit.display_name,
        manufacturer=unit.manufacturer,
        country=unit.country_of_origin,
        role=unit.role,
        introduced=str(unit.year_introduced),
        price=unit.price,
        tasks=(
            [str(task) for task in unit.iter_task_capabilities()]
            if isinstance(unit, AircraftType)
            else []
        ),
        # A few contain links. They are shown as text.
        description=unescape(re.sub(r"<[^>]+>", "", unit.description)),
        has_banner=banner_path_for(unit).exists(),
    )


@router.get("/banner", operation_id="get_unit_banner", response_class=Response)
def get_unit_banner(kind: UnitKind, name: str) -> Response:
    path = banner_path_for(find_unit_type(kind, name))
    if not path.exists():
        raise NotFoundError("There is no picture of that unit.")
    return Response(
        path.read_bytes(),
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=86400"},
    )
