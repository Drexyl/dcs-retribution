"""Who made the app, and what it is made of."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Credit:
    name: str
    reason: str
    url: str | None = None


REPOSITORY = "https://github.com/Drexyl/dcs-retribution"

HISTORY = (
    "Developed by Drexyl and based on DCS Retribution, an independent fork of DCS "
    "Liberation, which was originally developed by shdwp. DCS Liberation 2.0 is a "
    "partial rewrite based on this work by Khopa. DCS Retribution was forked during "
    "development of DCS Liberation v6.0.0 in 2022 by Raffson & MetalStormGhost."
)

CONTRIBUTORS = (
    "shdwp",
    "Khopa",
    "ColonelPanic",
    "RndName",
    "Roach",
    "Malakhit",
    "Wrycu",
    "calvinmorrow",
    "JohanAberg",
    "Deus",
    "SiKruger",
    "Mustang-25",
    "bgreman",
    "magwo",
    "SnappyComebacks",
    "kavinsky",
    "Schneefl0cke",
    "pbzweihander",
    "Raskil",
    "nosv1",
    "jake-lewis",
    "teamMOYA",
    "benedikt-wegmann",
    "movq",
    "bbirchnz",
    "eddiwood",
    "root0fall",
    "UKayeF",
    "Captain Cody",
    "steveveepee",
    "pedromagueija",
    "parithon",
    "TheCandianVendingMachine",
    "bwRavencl",
    "davidp57",
    "Plob",
    "Hawkmoon",
    "alrik11es",
    "Starfire13",
    "Hornet2041/Lion",
    "SgtFuzzle17",
    "Doc_of_Mur",
    "NickJZX",
    "Sith1144",
    "Raffson",
    "MetalStormGhost",
    "HolyOrangeJuice (WRL)",
    "Adecarcer",
    "pande4360",
    "zhexu14",
    "ColonelAkirNakesh",
    "Nosajthedevil",
    "kivipe",
    "Turbolious",
    "ingax01",
    "M-Chimiste",
    "tmz42",
    "Drexyl",
    "Druss99",
    "Biggus22",
    "StillClock1",
)

CREDITS = (
    Credit("rp-", "the pydcs framework"),
    Credit("Grimes (mrSkortch) & Speed", "the MIST framework"),
    Credit("Ciribob", "the JTACAutoLase.lua script"),
    Credit("Walder", "the Skynet-IADS script"),
    Credit("Anubis Yinepu", "the Hercules Cargo script"),
    Credit(
        "Freepik - Flaticon",
        "bug icons",
        "https://www.flaticon.com/free-icons/bug",
    ),
    Credit(
        "OpenStreetMap contributors",
        "map information, made available under the Open Database License (ODbL)",
        "https://osmdata.openstreetmap.de/",
    ),
    Credit(
        "Geofabrik",
        "OpenStreetMap data extracts",
        "https://download.geofabrik.de/index.html",
    ),
    Credit("NASA", "EarthData", "https://www.earthdata.nasa.gov/"),
    Credit(
        "Andriy Dankovych",
        "splash screen artwork (CC BY-SA)",
        "https://www.facebook.com/AndriyDankovych",
    ),
)
