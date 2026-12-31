import { selectOverview } from "../../api/campaignSlice";
import {
  useChangeSettingMutation,
  useCheatMoneyMutation,
  useGetSettingsQuery,
  useListMoneyCheatsQuery,
  useListSettingsFilesQuery,
  useLoadDefaultSettingsMutation,
  useLoadSettingsMutation,
  useSaveSettingsMutation,
} from "../../api/liberationApi";
import { useAppSelector } from "../../app/hooks";
import Dialog from "./Dialog";
import SavedFiles from "./SavedFiles";
import SettingsEditor from "./SettingsEditor";

function MoneyCheats({ turn }: { turn: string }) {
  const { data: amounts } = useListMoneyCheatsQuery();
  const [cheat, { isLoading }] = useCheatMoneyMutation();
  return (
    <div className="row money-cheats">
      Change Blue&apos;s budget:
      {amounts?.map((amount) => (
        <button
          key={amount}
          className="small"
          disabled={isLoading}
          onClick={() => cheat({ "if-match": turn, moneyRequest: { amount } })}
        >
          {amount > 0 ? "+" : "-"}${Math.abs(amount)}M
        </button>
      ))}
    </div>
  );
}

/** The open campaign's settings. Each change applies at once. */
export default function SettingsScreen(props: { onClose: () => void }) {
  const turn = String(useAppSelector(selectOverview)?.turn);
  const { data, isError, refetch } = useGetSettingsQuery(undefined, {
    refetchOnMountOrArgChange: true,
  });
  const files = useListSettingsFilesQuery(undefined, {
    refetchOnMountOrArgChange: true,
  });
  const [change, changing] = useChangeSettingMutation();
  const [save, saving] = useSaveSettingsMutation();
  const [load, loading] = useLoadSettingsMutation();
  const [loadDefaults, loadingDefaults] = useLoadDefaultSettingsMutation();
  const busy =
    changing.isLoading ||
    saving.isLoading ||
    loading.isLoading ||
    loadingDefaults.isLoading;
  return (
    <Dialog
      title="Campaign settings"
      label="Campaign settings"
      wide
      onClose={props.onClose}
      footer={<button onClick={props.onClose}>Close</button>}
    >
      <div className="row">
        <SavedFiles
          noun="settings"
          files={files.data ?? []}
          busy={busy}
          onLoad={async (name) => {
            await load({ "if-match": turn, settingsFileRequest: { name } });
            refetch();
          }}
          onSave={async (name) => {
            await save({ settingsFileRequest: { name } });
            files.refetch();
          }}
        />
        <button
          disabled={busy}
          title="Settings saved under the name Default are used for these"
          onClick={async () => {
            await loadDefaults({ "if-match": turn });
            refetch();
            files.refetch();
          }}
        >
          Use my defaults
        </button>
      </div>
      {data === undefined ? (
        <p>{isError ? "The settings can't be shown." : "Loading..."}</p>
      ) : (
        <SettingsEditor
          settings={data}
          busy={busy}
          onChange={async (request) => {
            await change({ "if-match": turn, changeSettingRequest: request });
            refetch();
          }}
          cheats={<MoneyCheats turn={turn} />}
        />
      )}
    </Dialog>
  );
}
