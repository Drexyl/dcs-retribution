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
runways and aprons, which the distances in `reckoning_placement.lua` depend on.

Seen in DCS 2.9.34.31370: groups created by script keep their group and unit ids, attack
and escort orders in the mission file find them, and Moose brigades and airwings accept
them as templates. Radio calls through SRS play, and two calls on one frequency wait for
each other. Pickup orders are not proven yet.
