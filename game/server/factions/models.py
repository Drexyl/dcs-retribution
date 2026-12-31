from __future__ import annotations

from pydantic import BaseModel

from game.data.doctrine import ALL_DOCTRINES
from game.factions import Faction
from game.factions.editing import FactionCategory, addable_to, id_of, items_in
from game.settings.editing import plain_text


class FactionItemJs(BaseModel):
    id: str
    name: str

    class Config:
        title = "FactionItem"


class FactionCategoryJs(BaseModel):
    category: FactionCategory
    title: str
    items: list[FactionItemJs]
    #: What could be added. Empty for those who can't change it.
    addable: list[FactionItemJs]

    class Config:
        title = "FactionUnits"


class FactionJs(BaseModel):
    name: str
    description: str
    authors: str
    country: str
    doctrine: str
    doctrines: list[str]
    has_jtac: bool
    #: Mods it needs, and where to get them.
    requirements: dict[str, str]
    categories: list[FactionCategoryJs]

    class Config:
        title = "Faction"

    @staticmethod
    def of(faction: Faction, editable: bool) -> FactionJs:
        return FactionJs(
            name=faction.name,
            description=plain_text(faction.description) or "",
            authors=faction.authors,
            country=faction.country.name,
            doctrine=faction.doctrine.name,
            doctrines=sorted({d.name for d in ALL_DOCTRINES} | {faction.doctrine.name}),
            has_jtac=faction.has_jtac,
            requirements=faction.requirements,
            categories=[
                FactionCategoryJs(
                    category=category,
                    title=category.title,
                    items=[
                        FactionItemJs(id=id_of(i), name=str(i))
                        for i in items_in(faction, category)
                    ],
                    addable=[
                        FactionItemJs(id=a.id, name=a.name)
                        for a in (addable_to(faction, category) if editable else ())
                    ],
                )
                for category in FactionCategory
            ],
        )
