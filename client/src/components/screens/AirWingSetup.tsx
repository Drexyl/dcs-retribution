import { selectOverview } from "../../api/campaignSlice";
import {
  AirWingSetup as Setup,
  Player,
  SquadronPlan,
  useConfigureAirWingMutation,
  useGetAirWingSetupQuery,
  useLoadAirWingMutation,
  useListAirWingFilesQuery,
  useSaveAirWingMutation,
} from "../../api/liberationApi";
import { useAppSelector } from "../../app/hooks";
import AirWingEditor from "./AirWingEditor";
import Dialog, { Confirm } from "./Dialog";
import SavedFiles from "./SavedFiles";
import { useState } from "react";

function Editor(props: { setup: Setup; side: Player; onClose: () => void }) {
  const { setup, side } = props;
  const turn = useAppSelector(selectOverview)?.turn;
  const [plans, setPlans] = useState<SquadronPlan[]>(setup.squadrons);
  const [confirming, setConfirming] = useState(false);
  const files = useListAirWingFilesQuery();
  const [configure, configured] = useConfigureAirWingMutation();
  const [save, saving] = useSaveAirWingMutation();
  const [load, loading] = useLoadAirWingMutation();
  const revision = String(turn);
  // Loading a saved air wing replaces every squadron.
  const disbanded = setup.squadrons.filter(
    (squadron) => !plans.some((plan) => plan.id === squadron.id),
  ).length;
  const request = { side, squadrons: plans };
  const busy = configured.isLoading || saving.isLoading || loading.isLoading;

  return (
    <Dialog
      title={`${side} air wing`}
      label="Air wing"
      wide
      onClose={props.onClose}
      footer={
        <>
          <button onClick={() => setPlans(setup.squadrons)}>Start over</button>
          <button onClick={props.onClose}>Cancel</button>
          <button
            className="go"
            disabled={busy}
            onClick={() => setConfirming(true)}
          >
            Apply
          </button>
        </>
      }
    >
      <SavedFiles
        noun="air wing"
        files={files.data ?? []}
        busy={busy}
        onLoad={async (name) => {
          const result = await load({ name, side, "if-match": revision });
          if ("data" in result) {
            setPlans(result.data);
          }
        }}
        onSave={async (name) => {
          await save({
            "if-match": revision,
            saveAirWingRequest: { ...request, name },
          });
          files.refetch();
        }}
      />
      <AirWingEditor setup={setup} plans={plans} onChange={setPlans} />
      {confirming && (
        <Confirm
          title="Change the air wing"
          action="Apply"
          onCancel={() => setConfirming(false)}
          onConfirm={async () => {
            const result = await configure({
              "if-match": revision,
              configureAirWingRequest: { ...request, before: setup.squadrons },
            });
            if (!("error" in result)) {
              props.onClose();
            }
          }}
        >
          <p>
            This side's missions for this turn are planned again from the start.
          </p>
          {disbanded > 0 && (
            <p className="warn">
              {disbanded === 1
                ? "1 squadron is disbanded, with its aircraft and pilots."
                : `${disbanded} squadrons are disbanded, with their aircraft and pilots.`}{" "}
              New squadrons start without aircraft. This can&apos;t be undone.
            </p>
          )}
        </Confirm>
      )}
    </Dialog>
  );
}

/** Changes the air wing of a campaign that has already started. */
export default function AirWingSetup(props: {
  side: Player;
  onClose: () => void;
}) {
  // What is being edited must not change under the user, so it is fetched only once.
  const { data, isFetching, isError } = useGetAirWingSetupQuery(
    { side: props.side },
    { refetchOnMountOrArgChange: true },
  );
  const [opened, setOpened] = useState<Setup | null>(null);
  if (opened === null) {
    // An earlier answer may be older than the last changes.
    if (data !== undefined && !isFetching) {
      setOpened(data);
    }
    return (
      <Dialog title="Air wing" label="Air wing" onClose={props.onClose}>
        <p>{isError ? "The air wing can't be shown." : "Loading..."}</p>
      </Dialog>
    );
  }
  return <Editor setup={opened} side={props.side} onClose={props.onClose} />;
}
