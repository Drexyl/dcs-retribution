import { CLASSIC_UI } from "./app/classic";
import LiberationMap from "./components/liberationmap";
import Notice from "./components/session/Notice";
import SessionBar from "./components/session/SessionBar";
import Shell from "./components/shell";
import { LayersPanel, ToolStrip } from "./components/shell/MapPanels";
import useEventStream from "./hooks/useEventSteam";

/** Only the map. The app's own window has the rest around it. */
function ClassicLayout() {
  return (
    <div className="classic">
      <LiberationMap />
      <ToolStrip />
      <LayersPanel />
      <SessionBar />
    </div>
  );
}

function App() {
  useEventStream();

  return (
    <div className="App">
      {CLASSIC_UI ? <ClassicLayout /> : <Shell />}
      <Notice />
    </div>
  );
}

export default App;
