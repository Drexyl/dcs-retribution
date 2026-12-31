import { Confirm } from "./Dialog";
import { Select, TextInput, same } from "./fields";
import { useState } from "react";

/** Keeps something in a file, for use in other campaigns. */
export default function SavedFiles(props: {
  // What is kept, such as "air wing".
  noun: string;
  files: string[];
  busy: boolean;
  onLoad: (name: string) => void;
  onSave: (name: string) => void;
}) {
  const { noun } = props;
  const [name, setName] = useState("");
  const [chosen, setChosen] = useState("");
  const [replacing, setReplacing] = useState(false);
  const known = props.files.includes(name);
  return (
    <div className="row">
      <Select
        label={`Saved ${noun}`}
        value={chosen}
        options={[["", `Choose saved ${noun}`], ...same(props.files)]}
        onChange={setChosen}
      />
      <button
        disabled={chosen === "" || props.busy}
        onClick={() => props.onLoad(chosen)}
      >
        Load
      </button>
      <TextInput
        label="Name to save as"
        placeholder="Name to save as"
        value={name}
        onCommit={(text) => setName(text.trim())}
      />
      <button
        disabled={name === "" || props.busy}
        onClick={() => (known ? setReplacing(true) : props.onSave(name))}
      >
        Save
      </button>
      {replacing && (
        <Confirm
          title={`Replace ${name}`}
          action="Replace"
          onCancel={() => setReplacing(false)}
          onConfirm={() => props.onSave(name)}
        >
          <p>This name is already used.</p>
        </Confirm>
      )}
    </div>
  );
}
