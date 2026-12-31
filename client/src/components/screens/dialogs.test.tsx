import Dialog, { Confirm } from "./Dialog";
import { NumberInput } from "./fields";
import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";

function Nested(props: { onClose: () => void }) {
  const [asking, setAsking] = useState(false);
  return (
    <Dialog title="Outer" label="Outer" onClose={props.onClose}>
      <button onClick={() => setAsking(true)}>Ask</button>
      {asking && (
        <Confirm
          title="Inner"
          action="Go"
          onConfirm={() => undefined}
          onCancel={() => setAsking(false)}
        >
          Sure?
        </Confirm>
      )}
    </Dialog>
  );
}

const press = (key: string, init = {}) =>
  fireEvent.keyDown(document.activeElement ?? document.body, { key, ...init });

test("Escape closes one dialog at a time, wherever the focus went", () => {
  const onClose = jest.fn();
  render(<Nested onClose={onClose} />);
  fireEvent.click(screen.getByText("Ask"));
  (document.activeElement as HTMLElement).blur();
  press("Escape");
  expect(screen.queryByRole("dialog", { name: "Inner" })).toBeNull();
  expect(onClose).not.toHaveBeenCalled();
  press("Escape");
  expect(onClose).toHaveBeenCalledTimes(1);
});

test("Tab stays inside the dialog", () => {
  render(<Nested onClose={() => undefined} />);
  const last = screen.getByText("Ask");
  last.focus();
  press("Tab");
  expect(document.activeElement).toBe(screen.getByLabelText("Close"));
  press("Tab", { shiftKey: true });
  expect(document.activeElement).toBe(last);
});

test("typing is kept when the value changes meanwhile", () => {
  const onCommit = jest.fn();
  const input = (value: number, commitsSame = false) => (
    <NumberInput
      label="Altitude"
      value={value}
      onCommit={onCommit}
      commitsSame={commitsSame}
    />
  );
  const { rerender } = render(input(100));
  const box = screen.getByLabelText("Altitude") as HTMLInputElement;
  fireEvent.change(box, { target: { value: "250" } });
  rerender(input(120));
  expect(box.value).toBe("250");
  fireEvent.blur(box);
  expect(onCommit).toHaveBeenLastCalledWith(250);
  expect(box.value).toBe("120");

  // Typing what is already shown only counts where it has an effect.
  const retype = () => {
    fireEvent.change(box, { target: { value: "1200" } });
    fireEvent.change(box, { target: { value: "120" } });
    fireEvent.blur(box);
  };
  retype();
  expect(onCommit).toHaveBeenCalledTimes(1);
  rerender(input(120, true));
  retype();
  expect(onCommit).toHaveBeenLastCalledWith(120);
});

test("typing is given up when the box is disabled", () => {
  const input = (disabled: boolean) => (
    <NumberInput
      label="Altitude"
      value={100}
      disabled={disabled}
      onCommit={() => undefined}
    />
  );
  const { rerender } = render(input(false));
  const box = screen.getByLabelText("Altitude") as HTMLInputElement;
  fireEvent.change(box, { target: { value: "250" } });
  rerender(input(true));
  expect(box.value).toBe("100");
});
