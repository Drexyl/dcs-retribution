import { ReactNode, useEffect, useRef, useState } from "react";

export function Field(props: {
  label: string;
  hint?: ReactNode;
  children: ReactNode;
}) {
  return (
    <label className="field">
      <span>{props.label}</span>
      {props.children}
      {props.hint && <span className="hint">{props.hint}</span>}
    </label>
  );
}

/**
 * Text that takes effect when it is finished: on Enter, or on leaving the box.
 *
 * What is being typed is kept if the value changes in the meantime.
 */
export function TextInput(props: {
  value: string;
  onCommit: (value: string) => void;
  label?: string;
  placeholder?: string;
  disabled?: boolean;
  type?: string;
  step?: number;
  min?: number;
  max?: number;
  className?: string;
  // For when typing the value that is shown still has an effect.
  commitsSame?: boolean;
}) {
  const { value, onCommit, label, commitsSame, ...rest } = props;
  const [draft, setDraft] = useState<string | null>(null);
  const cancelled = useRef(false);
  // A box that is disabled while typing in it doesn't say that it was left.
  useEffect(() => {
    if (props.disabled) {
      setDraft(null);
    }
  }, [props.disabled]);
  const commit = () => {
    if (
      draft !== null &&
      (commitsSame || draft !== value) &&
      !cancelled.current
    ) {
      onCommit(draft);
    }
    cancelled.current = false;
    setDraft(null);
  };
  return (
    <input
      type="text"
      {...rest}
      aria-label={label}
      value={draft ?? value}
      onChange={(e) => setDraft(e.target.value)}
      onBlur={commit}
      onKeyDown={(e) => {
        if (e.key === "Enter") {
          e.currentTarget.blur();
        } else if (e.key === "Escape" && draft !== null) {
          // Only undoes the typing. The next one closes the dialog.
          e.preventDefault();
          cancelled.current = true;
          e.currentTarget.blur();
        }
      }}
    />
  );
}

export function NumberInput(props: {
  value: number;
  onCommit: (value: number) => void;
  label?: string;
  min?: number;
  max?: number;
  step?: number;
  disabled?: boolean;
  className?: string;
  commitsSame?: boolean;
}) {
  const { value, onCommit, min, max } = props;
  return (
    <TextInput
      {...props}
      type="number"
      value={String(value)}
      onCommit={(text) => {
        const number = Number(text);
        if (text.trim() !== "" && Number.isFinite(number)) {
          onCommit(
            Math.min(max ?? Infinity, Math.max(min ?? -Infinity, number)),
          );
        }
      }}
    />
  );
}

export type Option = readonly [value: string, label: string];

export function Select(props: {
  value: string;
  options: readonly Option[];
  onChange: (value: string) => void;
  label?: string;
  disabled?: boolean;
}) {
  const known = props.options.some(([value]) => value === props.value);
  return (
    <select
      aria-label={props.label}
      value={props.value}
      disabled={props.disabled}
      onChange={(e) => props.onChange(e.target.value)}
    >
      {!known && <option value={props.value}>{props.value || "Choose"}</option>}
      {props.options.map(([value, label]) => (
        <option key={value} value={value}>
          {label}
        </option>
      ))}
    </select>
  );
}

export const named = (items: { id: string; name: string }[]): Option[] =>
  items.map((item) => [item.id, item.name]);

export const same = (values: readonly string[]): Option[] =>
  values.map((value) => [value, value]);

export function Check(props: {
  checked: boolean;
  onChange: (checked: boolean) => void;
  disabled?: boolean;
  children: ReactNode;
}) {
  return (
    <label className="check">
      <input
        type="checkbox"
        checked={props.checked}
        disabled={props.disabled}
        onChange={(e) => props.onChange(e.target.checked)}
      />
      {props.children}
    </label>
  );
}

export function Tabs<T extends string>(props: {
  tabs: Record<T, string>;
  current: T;
  onChange: (tab: T) => void;
}) {
  return (
    <nav className="tabs">
      {(Object.keys(props.tabs) as T[]).map((tab) => (
        <button
          key={tab}
          aria-current={props.current === tab ? "page" : undefined}
          onClick={() => props.onChange(tab)}
        >
          {props.tabs[tab]}
        </button>
      ))}
    </nav>
  );
}
