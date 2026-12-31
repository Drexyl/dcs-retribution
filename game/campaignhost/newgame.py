"""A campaign that is being set up, before it replaces the open one."""

from __future__ import annotations

import json
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass, fields
from datetime import date, datetime
from pathlib import Path
from typing import Any, TYPE_CHECKING

from game import persistency
from game.campaignloader.campaign import Campaign
from game.dcs.aircrafttype import AircraftType
from game.factions import FACTIONS, Faction
from game.settings import Settings
from game.settings.editing import copy_into, copy_of, load_defaults
from game.theater.player import Player
from game.theater.start_generator import (
    GameGenerator,
    GeneratorSettings,
    ModSettings,
)

if TYPE_CHECKING:
    from game import Game

MAX_BUDGET = 5000
TIME_PERIODS = {
    "WW2 - Winter [1944]": date(1944, 1, 1),
    "WW2 - Spring [1944]": date(1944, 4, 1),
    "WW2 - Summer [1944]": date(1944, 6, 1),
    "WW2 - Fall [1944]": date(1944, 10, 1),
    "Early Cold War - Winter [1952]": date(1952, 1, 1),
    "Early Cold War - Spring [1952]": date(1952, 4, 1),
    "Early Cold War - Summer [1952]": date(1952, 6, 1),
    "Early Cold War - Fall [1952]": date(1952, 10, 1),
    "Cold War - Winter [1970]": date(1970, 1, 1),
    "Cold War - Spring [1970]": date(1970, 4, 1),
    "Cold War - Summer [1970]": date(1970, 6, 1),
    "Cold War - Fall [1970]": date(1970, 10, 1),
    "Late Cold War - Winter [1985]": date(1985, 1, 1),
    "Late Cold War - Spring [1985]": date(1985, 4, 1),
    "Late Cold War - Summer [1985]": date(1985, 6, 1),
    "Late Cold War - Fall [1985]": date(1985, 10, 1),
    "Gulf War - Winter [1990]": date(1990, 1, 1),
    "Gulf War - Spring [1990]": date(1990, 4, 1),
    "Gulf War - Summer [1990]": date(1990, 6, 1),
    "Mid-90s - Winter [1995]": date(1995, 1, 1),
    "Mid-90s - Spring [1995]": date(1995, 4, 1),
    "Mid-90s - Summer [1995]": date(1995, 6, 1),
    "Mid-90s - Fall [1995]": date(1995, 10, 1),
    "Gulf War - Fall [1990]": date(1990, 10, 1),
    "Modern - Winter [2010]": date(2010, 1, 1),
    "Modern - Spring [2010]": date(2010, 4, 1),
    "Modern - Summer [2010]": date(2010, 6, 1),
    "Modern - Fall [2010]": date(2010, 10, 1),
    "Georgian War [2008]": date(2008, 8, 7),
    "Syrian War [2011]": date(2011, 3, 15),
    "6 days war [1967]": date(1967, 6, 5),
    "Yom Kippour War [1973]": date(1973, 10, 6),
    "First Lebanon War [1982]": date(1982, 6, 6),
    "Arab-Israeli War [1948]": date(1948, 5, 15),
}

DEFAULT_START_DATE = TIME_PERIODS["Mid-90s - Spring [1995]"]

#: The mods that a campaign can use, by their name in ModSettings.
MODS = {
    "a4_skyhawk": "A-4E Skyhawk (v2.3.0)",
    "a6a_intruder": "A-6A Intruder (v2.7.5.01)",
    "a7e_corsair2": "A-7E Corsair II",
    "hercules": "C-130J-30 Super Hercules (v6.8.2)",
    "coldwarassets": "Cold War Assets mod (v1.2)",
    "chinesemilitaryassetspack": "CurrentHill Chinese Military Assets pack (1.1.4)",
    "iranmilitaryassetspack": "CurrentHill Iran Military Assets pack (2.1.0)",
    "russianmilitaryassetspack": "CurrentHill Russian Military Assets pack (2.0.0)",
    "swedishmilitaryassetspack": "CurrentHill Swedish Military Assets pack (1.10)",
    "usamilitaryassetspack": "CurrentHill USA Military Assets pack (1.5.0)",
    "ukmilitaryassetspack": "CurrentHill UK Military Assets pack (1.1.2)",
    "ukrainemilitaryassetspack": "CurrentHill Ukraine Military Assets pack (2.0.0)",
    "ea6b_prowler": "EA-6B Prowler (v2.9.4.102)",
    "e7a_wedgetail": "E-7A Wedgetail (AI Only, EW Capable)",
    "f100_supersabre": "F-100 Super Sabre (v2.7.18.30765 patch 20.10.22)",
    "f104_starfighter": "F-104 Starfighter (v2.7.11.222.01)",
    "f105_thunderchief": "F-105 Thunderchief (v2.7.12.23x)",
    "f106_deltadart": "F-106 Delta Dart (v2.9.4.101)",
    "f15d_baz": "F-15D Baz (v1.0)",
    "f_15_idf": "F-15I Ra'am (v1.0 by IDF Mods Project)",
    "f_16_idf": "F-16I Sufa & F-16D (v3.6 by IDF Mods Project)",
    "f22_raptor": "F-22A Raptor (v2.0.0 released May 2025)",
    "VSN_F35": "F-35A/B/C Lightning II (v2.9.2.103 FC3 EFM)",
    "f4bc_phantom": "F-4B/C Phantom II (2.8.7.204)",
    "f4e_expanded_weapons": "F-4E Expanded Weapons (v1.0.11)",
    "f84g_thunderjet": "F-84G Thunderjet (v2.5.7.01)",
    "f111c": "F-111C Aardvark (Warpig Production v2.260208)",
    "f9f_panther": "F9F Panther (v2.8.7.101)",
    "fa_18efg": "F/A-18E/F/G Super Hornet (version 2.4.5.260501.RC1)",
    "fa18ef_tanker": "F/A-18E/F Super Hornet AI Tanker (version 2.4.5.260501.RC1)",
    "frenchpack": "Frenchpack (v4.9.1)",
    "high_digit_sams": "High Digit SAMs (v2.1.0, Auranis)",
    "high_digit_sams_ultimate": (
        "High Digit SAMs - Ultimate Compilation (v1.4.4, dcs-sams)"
    ),
    "irondome": "IDF Assets Pack (v1.1 by IDF Mods Project)",
    "jas39_gripen": "JAS 39 Gripen (v1.8.5-beta)",
    "mig31bm_foxhound": "MiG-31BM (v2.62)",
    "mam": "Military Aircraft Mod (v1.7.2 - AI Only)",
    "mirage_3": "Mirage III (v2.5.7.01)",
    "oh_6": "OH-6 Cayuse (v1.7)",
    "oh_6_vietnamassetpack": "OH-6 Vietnam Asset Pack (v1.0)",
    "ov10a_bronco": "OV-10A Bronco",
    "sk_60": "Saab 105/SK-60B (v1.2.1)",
    "spanishnavypack": "Spanish Naval Assets pack (desdemicabina 3.2.0)",
    "SWPack": "Star Wars Modpack 2.54+",
    "su15_flagon": "Su-15 Flagon (v1.0)",
    "su30_flanker_h": "Su-30 Flanker-H (v2.8.04b + CWS 3.72)",
    "su35s_flanker_m": "Su-35S Flanker-M (v2.0.27b)",
    "su57_felon": "Su-57 Felon (build-04)",
    "super_etendard": "Super Étendard (v2.5.5)",
    "tornado_adv": "Tornado F3 ADV (1.0)",
    "uh_60l": "UH-60L Black Hawk (v2.1.5)",
    "vietnamwarvessels": "Vietnam War Vessels (v3.0.0 by TeTeT)",
}

#: They rename each other's units, so a campaign made for one has sites with missing
#: pieces on the other.
EXCLUSIVE_MODS = frozenset({"high_digit_sams", "high_digit_sams_ultimate"})

#: Campaigns spell some options differently.
CAMPAIGN_KEYS = {
    "VSN_F35": "vsnf35",
    "squadrons_start_full": "squadron_start_full",
}


class NewGameError(Exception):
    """The message says what is wrong with the choices so far."""


@dataclass
class GeneratorOptions:
    player_money: int
    enemy_money: int
    inverted: bool = False
    advanced_iads: bool = False
    no_carrier: bool = False
    no_lha: bool = False
    no_player_navy: bool = False
    no_enemy_navy: bool = False
    squadrons_start_full: bool = False


def campaign_id(campaign: Campaign) -> str:
    """Campaigns of the user's own may have the same file name as ours."""
    is_ours = campaign.path.is_relative_to(Path("resources/campaigns"))
    return f"{'app' if is_ours else 'own'}-{campaign.path.name}"


def load_campaigns() -> dict[str, Campaign]:
    campaigns = sorted(Campaign.load_each(), key=lambda c: c.name.lower())
    return {campaign_id(c): c for c in campaigns}


def _wanted_by(campaign: Campaign, name: str) -> bool:
    key = CAMPAIGN_KEYS.get(name, name)
    return bool(campaign.settings.get(key, campaign.settings.get(name, False)))


class NewGameDraft:
    def __init__(self, campaigns: dict[str, Campaign]) -> None:
        if not campaigns:
            raise NewGameError("There are no campaigns to choose from.")
        self.campaigns = campaigns
        self.settings = Settings()
        #: Set once it has been generated, when only the air wings can be changed.
        self.game: Game | None = None
        compatible = [k for k, c in campaigns.items() if c.is_compatible]
        self.choose_campaign(compatible[0] if compatible else next(iter(campaigns)))

    def choose_campaign(self, identifier: str) -> None:
        """Starts over with what the campaign recommends."""
        campaign = self.campaigns.get(identifier)
        if campaign is None:
            raise NewGameError("There is no such campaign.")
        self.campaign_id = identifier
        self.campaign = campaign
        self.start_date = campaign.recommended_start_date or DEFAULT_START_DATE
        self.options = GeneratorOptions(
            player_money=campaign.recommended_player_money,
            enemy_money=campaign.recommended_enemy_money,
            advanced_iads=campaign.advanced_iads,
            **{
                name: _wanted_by(campaign, name)
                for name in (
                    "no_carrier",
                    "no_lha",
                    "no_player_navy",
                    "no_enemy_navy",
                    "squadrons_start_full",
                )
            },
        )
        self.mods = ModSettings(
            **{f.name: _wanted_by(campaign, f.name) for f in fields(ModSettings)}
        )
        self.factions = {
            Player.BLUE: self._faction(campaign.recommended_player_faction),
            Player.RED: self._faction(campaign.recommended_enemy_faction),
        }
        self.load_default_settings()

    @staticmethod
    def _faction(name: str) -> Faction:
        """A copy, so that changes here don't affect other new games."""
        if name not in FACTIONS.factions:
            name = next(iter(FACTIONS))
        return deepcopy(FACTIONS[name])

    def load_default_settings(self) -> None:
        settings, campaign = self.settings, self.campaign
        copy_into(settings, Settings().__dict__)
        load_defaults(persistency.settings_dir(), settings)
        state = dict(settings.__dict__)
        wanted = Settings.deserialize_state_dict(dict(campaign.settings))
        plugins = {**state["plugins"], **wanted.pop("plugins", {})}
        state.update({k: v for k, v in wanted.items() if k in state})
        state["plugins"] = plugins
        copy_into(settings, state)
        settings.player_income_multiplier = (
            campaign.recommended_player_income_multiplier
        )
        settings.enemy_income_multiplier = campaign.recommended_enemy_income_multiplier

    def choose_faction(self, side: Player, name: str) -> None:
        if name not in FACTIONS.factions:
            raise NewGameError("There is no such faction.")
        self.factions[side] = self._faction(name)

    def set_inverted(self, inverted: bool) -> None:
        if inverted is not self.options.inverted:
            self.options.inverted = inverted
            self.factions = {
                Player.BLUE: self.factions[Player.RED],
                Player.RED: self.factions[Player.BLUE],
            }

    def change_options(self, **changes: Any) -> None:
        options = self.options
        for name in ("player_money", "enemy_money"):
            if name in changes and not 0 <= changes[name] <= MAX_BUDGET:
                raise NewGameError(f"Budgets are from 0 to {MAX_BUDGET}.")
        if changes.get("advanced_iads") and not self.campaign.advanced_iads:
            raise NewGameError("This campaign doesn't support advanced IADS.")
        if (inverted := changes.pop("inverted", None)) is not None:
            self.set_inverted(inverted)
        for name, value in changes.items():
            setattr(options, name, value)

    def use_mod(self, name: str, used: bool) -> None:
        if name not in MODS:
            raise NewGameError("There is no such mod.")
        if used and name in EXCLUSIVE_MODS:
            for other in EXCLUSIVE_MODS:
                setattr(self.mods, other, False)
        setattr(self.mods, name, used)

    def save_faction(
        self, side: Player, path: Path, name: str, description: str, authors: str
    ) -> None:
        """Makes a side's faction available to later campaigns too."""
        faction = self.factions[side]
        saved = deepcopy(faction)
        saved.name = name
        saved.description = description
        saved.authors = authors
        with path.open("w", encoding="utf-8") as file:
            json.dump(saved.to_dict(), file, indent=2)
        FACTIONS.factions[name] = saved
        self.factions[side] = deepcopy(saved)

    def generate(self) -> Game:
        """Slow. The draft stays usable, for going back and generating again."""
        campaign, options = self.campaign, self.options
        theater = campaign.load_theater(options.advanced_iads)
        generator = GameGenerator(
            deepcopy(self.factions[Player.BLUE]),
            deepcopy(self.factions[Player.RED]),
            theater,
            campaign.load_air_wing_config(theater),
            copy_of(self.settings),
            GeneratorSettings(
                start_date=datetime.combine(self.start_date, datetime.min.time()),
                start_time=campaign.recommended_start_time,
                player_budget=options.player_money,
                enemy_budget=options.enemy_money,
                inverted=options.inverted,
                advanced_iads=options.advanced_iads,
                no_carrier=options.no_carrier,
                no_lha=options.no_lha,
                no_player_navy=options.no_player_navy,
                no_enemy_navy=options.no_enemy_navy,
                tgo_config=campaign.load_ground_forces_config(),
                carrier_config=campaign.load_carrier_config(),
                squadrons_start_full=options.squadrons_start_full,
            ),
            deepcopy(self.mods),
            campaign_name=campaign.name,
        )
        self.game = generator.generate()
        return self.game

    def finish(self, configure: Callable[[Game], None]) -> Game:
        """Begins the generated campaign, after a last change to its air wings."""
        game = self.game
        if game is None:
            raise NewGameError("Generate the campaign first.")
        configure(game)
        hercules = AircraftType.named("C-130J-30 Super Hercules")
        if any(hercules in c.air_wing.squadrons for c in (game.blue, game.red)):
            game.settings.set_plugin_option("herculescargo", True)
        game.begin_turn_0(squadrons_start_full=self.options.squadrons_start_full)
        return game
