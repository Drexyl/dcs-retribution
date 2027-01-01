# Test missions for DCS

The other tests run the mission scripts in a stand-in for DCS, which can't show how DCS
itself behaves. These small missions can. They need no flying: load one, let it run, and
it writes down what passed.

    python -m tests.insim.make_missions

writes them to `dcs-test-missions/`. Each check that matters has a control, which does
the same with a group from the mission file. If a control fails, the setup is wrong and
the check next to it says nothing.

Results go to the screen, to `dcs.log` (lines with `RECKONING-TEST`) and, if the mission
scripting environment allows it, to `Saved Games\DCS\Logs\reckoning-test-<name>.txt`.

`reckoning-test-3-placement` also has lines that start with "measured". They always pass:
they show what DCS's undocumented `Disposition.getSimpleZones` says about woods, towns,
runways and aprons, which the distances in `reckoning_placement.lua` depend on. Only a
look at the F10 map shows whether it knows about trees. The mission looks for the densest
wood near Kobuleti and marks it: blue cars should stand in gaps, red trucks under trees.

`reckoning-test-4-pickups` shows whether soldiers board AI helicopters. It writes a
timeline of each pickup to `dcs.log` (lines with `RECKONING-TEST|PICKUP`).

`reckoning-test-5-movement` shows whether convoys and ships get where they should. At the
"Front line groups" mark on the F10 map, look whether the groups stand and drive in
believable formations. "measured: depth" shows the surface and depth that DCS reports.

`reckoning-test-6-recon` shows whether cameras and sensors work: a flight without players
photographs a depot and lands, and a drone and two attack aircraft come across trucks that
have to be reported. Lines that start with "flown" only appear if you fly as well.

`reckoning-test-7-air-defence` shows whether a missile site run by MOOSE wakes up in time,
whether parked fighters of both sides start, find and engage a raid and land again, and
whether the AWACS controller works. The raids can't be shot down and don't shoot.

`reckoning-test-8-logistics` shows whether fuel and weapons used are counted, whether a
missile site without missiles holds its fire until some arrive, and whether supply crates
appear. Lines with "measured" show what DCS does with the fuel in an airfield's warehouse.
Fly the Huey or Mi-8 at Kutaisi to Senaki to try the "Supplies" menu.

`reckoning-test-9-airfields` takes an hour (15 minutes at 4x). It shows whether an AI
flight still starts and lands at an airfield with a tower, whether that tower counts it as
traffic, and whether a carrier turns into the wind for a request and for an aircraft that
comes to land, and goes back afterwards. The rest needs a player at Kutaisi and one on the
carrier: the "Airfield information", "Carriers" and tower menus, ATIS on 119.5 and tower on
263.0 over SRS, and whether the carrier's TACAN (74X) still works after it has turned.
Take the Hornet on the carrier only after the results are in, because a player on deck
makes the carrier turn as well.

`reckoning-test-10-missions` shows whether AI helicopters land in the field for medevac and
special forces, whether a transport aircraft drops engineers, whether a forward air
controller and a listening aircraft find their targets, and whether a destroyer fires 20
shells at a mark and stops. For players at Kutaisi: a Huey (medevac, with green smoke), an
F-15C (scramble call when the raid comes close), an A-10A (FAC(A) menu), a C-130J (drop
engineers over Senaki) and a Hornet (killbox on the F10 map). All have a "My mission" menu.

`reckoning-test-11-performance` takes 36 minutes. It shows whether groups that sleep
(MOOSE's Tiresias) wake up in time to shoot at aircraft and tanks, whether AI pilots who
search an area still find them, whether planned targets are attacked as usual, whether losses of sleeping groups count, and whether jets still fire
anti-radiation missiles at a missile site from far away. Then it wakes everybody, and
"measured" compares how many steps of the simulation DCS makes per second. Keep the time
acceleration and the view the same all the time, or those two numbers mean nothing.

Seen in DCS 2.9.34.31370:

- Groups created by script keep their group and unit ids, and attack and escort orders in
  the mission file find them. Moose brigades and airwings accept them as templates.
- Groups in the mission file can be created anew at mission start under the same name and
  id, without being reported as lost.
- Radio calls through SRS play, and two calls on one frequency wait for each other.
- A unit takes the clear ground within 16 to 18 m of it. In the open, places are 5 to 7 m
  apart. Checking 13 units took 0.04 s.
- Soldiers appear to board AI helicopters with the orders that CSAR flights use, also
  those created by script. Each walked to the helicopter, which left after 54 to 82
  seconds although its orders allow 300, and none were seen on the map afterwards.
  Scripts can't tell: the soldier still exists, alive, at the place where he boarded.
- Two jets that were ordered from 60 km away to attack a group that was asleep never fired.
  There was no group to compare it with in that run. The campaign doesn't give such orders.
- Letting 65 groups with 380 vehicles sleep gave 985 instead of 922 simulation steps per
  second, 7% more.
