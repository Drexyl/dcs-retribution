import LiberationMap from "./components/liberationmap";
import Notice from "./components/session/Notice";
import SessionBar from "./components/session/SessionBar";
import useEventStream from "./hooks/useEventSteam";

function App() {
  useEventStream();

  return (
    <div className="App">
      <LiberationMap />
      <SessionBar />
      <Notice />
    </div>
  );
}

export default App;
