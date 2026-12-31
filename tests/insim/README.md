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
