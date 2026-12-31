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
look at the F10 map shows whether it knows about trees: blue cars should stand in the
gaps of the wood, red trucks under the trees.

`reckoning-test-4-pickups` tries several forms of the troop transport orders.

Seen in DCS 2.9.34.31370:

- Groups created by script keep their group and unit ids, and attack and escort orders in
  the mission file find them. Moose brigades and airwings accept them as templates.
- Groups in the mission file can be created anew at mission start under the same name and
  id, without being reported as lost.
- Radio calls through SRS play, and two calls on one frequency wait for each other.
- A unit takes the clear ground within 16 to 18 m of it. In the open, places are 5 to 7 m
  apart. Checking 13 units took 0.04 s.
- With the orders that CSAR flights use, the helicopter lands but the soldier doesn't
  board. Whether another form works is what test 4 is for.
