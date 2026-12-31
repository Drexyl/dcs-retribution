import Notice from "./components/session/Notice";
import Shell from "./components/shell";
import useEventStream from "./hooks/useEventSteam";

function App() {
  useEventStream();

  return (
    <div className="App">
      <Shell />
      <Notice />
    </div>
  );
}

export default App;
