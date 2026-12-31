from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field

from game.campaignhost.newgame import MAX_BUDGET, MODS, TIME_PERIODS, NewGameDraft
from game.campaignloader.campaign import Campaign
from game.factions import FACTIONS
from game.settings.editing import plain_text
from game.theater import Player
from ..factions.models import FactionJs


class CampaignJs(BaseModel):
    id: str
    name: str
    map: str
    authors: str
    description: str
    compatible: bool
    version: str
    #: From 0 (demanding) to 3 (light).
    performance: int
    blue_faction: str
    red_faction: str

    class Config:
        title = "Campaign"

    @staticmethod
    def of(identifier: str, campaign: Campaign) -> CampaignJs:
        major, minor = campaign.version
        return CampaignJs(
            id=identifier,
            name=campaign.name,
            map=str(campaign.data.get("theater", "")),
            authors=campaign.authors,
            # Anyone can write a campaign, so none of its HTML is passed on.
            description=plain_text(campaign.description) or "",
            compatible=campaign.is_compatible,
            version=f"{major}.{minor}",
            performance=campaign.performance,
            blue_faction=campaign.recommended_player_faction,
            red_faction=campaign.recommended_enemy_faction,
        )


class NewGameOptionsJs(BaseModel):
    player_money: int
    enemy_money: int
    inverted: bool
    advanced_iads: bool
    no_carrier: bool
    no_lha: bool
    no_player_navy: bool
    no_enemy_navy: bool
    squadrons_start_full: bool

    class Config:
        title = "NewGameOptions"


class ModJs(BaseModel):
    id: str
    name: str
    used: bool

    class Config:
        title = "Mod"


class TimePeriodJs(BaseModel):
    name: str
    start: date

    class Config:
        title = "TimePeriod"


class DraftFactionJs(BaseModel):
    side: Player
    faction: FactionJs

    class Config:
        title = "DraftFaction"


class NewGameJs(BaseModel):
    campaign_id: str
    start_date: date
    periods: list[TimePeriodJs]
    options: NewGameOptionsJs
    max_money: int
    can_use_advanced_iads: bool
    factions: list[DraftFactionJs]
    faction_names: list[str]
    mods: list[ModJs]
    #: True once only its air wings are left to be checked.
    generated: bool

    class Config:
        title = "NewGame"

    @staticmethod
    def of(draft: NewGameDraft) -> NewGameJs:
        return NewGameJs(
            campaign_id=draft.campaign_id,
            start_date=draft.start_date,
            periods=[TimePeriodJs(name=n, start=d) for n, d in TIME_PERIODS.items()],
            options=NewGameOptionsJs(**draft.options.__dict__),
            max_money=MAX_BUDGET,
            can_use_advanced_iads=draft.campaign.advanced_iads,
            factions=[
                DraftFactionJs(
                    side=side, faction=FactionJs.of(draft.factions[side], editable=True)
                )
                for side in (Player.BLUE, Player.RED)
            ],
            faction_names=sorted(FACTIONS, key=str.lower),
            mods=[
                ModJs(id=mod, name=name, used=bool(getattr(draft.mods, mod)))
                for mod, name in MODS.items()
            ],
            generated=draft.game is not None,
        )


class NewGameOptionsRequest(BaseModel):
    """Only what is given is changed."""

    player_money: int | None = None
    enemy_money: int | None = None
    inverted: bool | None = None
    advanced_iads: bool | None = None
    no_carrier: bool | None = None
    no_lha: bool | None = None
    no_player_navy: bool | None = None
    no_enemy_navy: bool | None = None
    squadrons_start_full: bool | None = None


class NewGameRequest(BaseModel):
    """Only what is given is changed."""

    #: Starts over with what this campaign recommends.
    campaign_id: str | None = Field(default=None, max_length=300)
    start_date: date | None = None
    options: NewGameOptionsRequest | None = None
    mod: str | None = Field(default=None, max_length=100)
    use_mod: bool = False


class SaveFactionRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(max_length=10_000)
    authors: str = Field(max_length=300)
