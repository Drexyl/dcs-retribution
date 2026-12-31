# Where every Qt action went

The Qt dialogs were replaced by one web interface that the app's window and browsers both
show. This list maps each action of the old dialogs to its new home. The old code is in the
git history before "Remove the ported Qt dialogs".

Screens are in `client/src/components/screens`, the main screen is in
`client/src/components/shell`, and the operations are in `game/commands` and
`game/campaignhost`.

## Main window (`QLiberationWindow`, `QTopPanel`, `ato.py`, info panel)

| Old action | New home |
|---|---|
| New game, open, save, save as (Ctrl+N, O, S, A) | Header and Settings page; same shortcuts in the app's window (`useShortcuts`) |
| File picker for saves elsewhere on the PC | "Look in another folder" and "Save in another folder", in the app's window only |
| Preferences, import layouts, logs, about, exit | Settings page |
| Discord, manual, source code, releases, forum, issues, Ukraine map, Pretense Discord | Settings page, "Links" |
| Generate a Pretense mission | Settings page |
| Settings, notes | Settings page |
| Stats | Intel page, "Statistics" |
| Load the last save at start | Unchanged; a save that can't be read shows a notice |
| Motorpool placement warning | Notice below the header |
| Ask to save before quitting | Unchanged |
| Budget box | Budget card, which opens the finances |
| Factions, turn, weather, wind, cloud base | Factions, Turn and Weather cards |
| Change time and weather | Pencil on the Weather card: `ConditionsScreen` |
| Intel box | Intel card and Intel page |
| Air wing, transfers | Misc card: Assets page |
| Pass turn, begin campaign, take off | Proceed card |
| Take off without players, or with late flights | The same questions, in `Mission.tsx` |
| Simulation speed | Proceed card, with `--show-sim-speed-controls`; the status bar shows it |
| Show the OPFOR's ATO | ATO panel, for the admin only |
| Package list: edit, clone, cancel, double click, Delete key | Packages panel and page |
| Flight list: edit, clone, cancel or abort, double click | Flights panel and Packages page |
| Messages | Info Panel |

## Packages and flights

| Old action | New home (`PackageScreen`, `FlightScreen`) |
|---|---|
| Plan a package at a target | Right click on the map, or "Plan a package" on a base or site |
| Name, time over target, ASAP | Package screen |
| Add, edit, delete or abort a flight; delete the package | Package screen; the package is deleted from the Packages panel |
| Auto-create, with the choice of tasks | "Auto-create" |
| Warning about a package with only escorts | Shown in the package |
| Flight creator: task, aircraft, squadron, size, start type, divert, name | "Add flight": `NewFlight` |
| Flight creator: pilots and players | General tab of the flight, which opens after adding it |
| Size, pilots, player slots, change squadron | General tab |
| Start type, divert field, custom name, offset (early or late) | General tab |
| Callsign, frequency, TACAN, with double booking and guard warnings | General tab: `comms.tsx` |
| Loadout list, custom loadout, pylons, fuel, weapons by date | Payload tab |
| Weapon settings | "Settings" next to the pylon: `WeaponSettings` |
| Save and back up loadouts | Payload tab |
| Aircraft properties, laser codes, same loadout for everyone | Payload tab |
| Livery per flight member | Payload tab |
| Waypoint names and altitudes, altitude for the whole route | Waypoints tab |
| Insert, delete, add a landing, add a known place | Waypoints tab |
| Warning that the plan becomes custom | "Make this a custom plan?" |
| Plan again, as the same or another task | Waypoints tab and `useReplan` |

## Bases and sites

| Old action | New home (`BaseScreen`, `SiteScreen`) |
|---|---|
| Buy and sell aircraft and vehicles; Shift 10, Ctrl 5 | Base screen: `TradeTable` |
| Unit information | Name of the unit: `UnitInfo` |
| Planned flights at the base | Base screen |
| Front line stances | Base screen |
| Departing convoys and ships, attack them | Base screen |
| Transfer units, only by air | "Transfer units": `NewTransfer` |
| Repair the runway | Base screen |
| Radio, TACAN, ICLS, Link 4 | Base screen: `comms.tsx` |
| Attack the base | "Plan a package" |
| Cheats: capture or sink, runway, move the front | Base screen, when switched on |
| Ground object: units, buildings, repair, disband, heading, face the enemy, hide on MFDs | Site screen |
| Buy or replace a ground object | "Buy" or "Replace": `BuySite` |

## Air wing, transfers, finances and intel

| Old action | New home |
|---|---|
| Squadron list, inventory, only unassigned aircraft | Assets page: `AirWing` |
| Squadron: automatic tasks, primary task, livery, move, buy and sell | `SquadronScreen` |
| Pilots: rename, player or AI, leave | `SquadronScreen` |
| Warning about parking places | `SquadronScreen` and `AirWingEditor` |
| Air wing configuration, with presets, saving and loading | `AirWingSetup`, `AirWingEditor` |
| Edit the faction during a campaign | Assets page, "Faction": `FactionEditor` |
| Pending transfers and cancelling them | Assets page, "Transfers" |
| Finances | Assets page, "Finances" |
| Intel: air forces, ground forces, economy, enemy | Intel page |

## Campaign and app

| Old action | New home |
|---|---|
| Settings pages, plugins and their options | `SettingsScreen`, `SettingsEditor` |
| Save and load settings | `SettingsScreen` |
| Money cheat and the other cheats | `SettingsScreen`, "Cheats" |
| Waiting for the mission: summary, give up, accept, choose a results file | `MissionScreen` |
| Debriefing | `DebriefingScreen`; also on the Intel page afterwards |
| Won or lost | Notice with the result |
| Statistics charts | `StatisticsScreen`, also as a table |
| Notes, logs | `Papers.tsx` |
| New game: campaign, period, factions, options, mods, settings | `NewGame` |
| Save an edited faction | `NewGame`, "Save this faction" |
| Preferences | `PreferencesScreen` |

## New with the port

- "The AI plans ...'s missions each turn" on the Assets page lets a side plan everything itself.
- Everything except the file pickers also works in a browser, as far as the account's role allows.

## Still in Qt

The window itself, the splash screen, the first start window, the folder and file pickers,
the question about saving before quitting, and the message for unexpected errors.
