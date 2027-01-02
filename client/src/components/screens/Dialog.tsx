import { Icon } from "../shell/icons";
import { ReactNode, useEffect, useRef } from "react";

/** The panels of the open dialogs. The keyboard belongs to the last one. */
const open: HTMLElement[] = [];

const FOCUSABLE =
  "a[href], button:not(:disabled), input:not(:disabled):not([hidden]), " +
  "select:not(:disabled), textarea:not(:disabled), summary";

/** Keeps Tab from reaching what is behind the dialog. */
function keepFocus(event: KeyboardEvent, panel: HTMLElement) {
  const inside = [...panel.querySelectorAll<HTMLElement>(FOCUSABLE)];
  const first = inside[0] ?? panel;
  const last = inside[inside.length - 1] ?? panel;
  const focused = document.activeElement;
  const isOutside = !panel.contains(focused);
  if (event.shiftKey) {
    if (isOutside || focused === first || focused === panel) {
      event.preventDefault();
      last.focus();
    }
  } else if (isOutside || focused === last) {
    event.preventDefault();
    first.focus();
  }
}

/** A window over the rest of the app. */
export default function Dialog(props: {
  title: ReactNode;
  // What screen readers call it.
  label: string;
  wide?: boolean;
  // Takes up most of the window, whatever is in it.
  full?: boolean;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
}) {
  const panel = useRef<HTMLDivElement>(null);
  const { onClose } = props;
  const close = useRef(onClose);
  close.current = onClose;

  useEffect(() => {
    const before = document.activeElement;
    const element = panel.current;
    if (element === null) {
      return;
    }
    element.focus();
    open.push(element);
    // On the document, because the focus is lost when a focused button goes away.
    const onKeyDown = (event: KeyboardEvent) => {
      if (open[open.length - 1] !== element || event.defaultPrevented) {
        return;
      }
      if (event.key === "Escape") {
        // Closing may make the dialog below this one the last.
        event.stopImmediatePropagation();
        close.current();
      } else if (event.key === "Tab") {
        keepFocus(event, element);
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      open.splice(open.indexOf(element), 1);
      if (before instanceof HTMLElement) {
        before.focus();
      }
    };
  }, []);

  return (
    <div className="screen-backdrop">
      <div
        className={`screen ${props.full ? "full" : props.wide ? "wide" : ""}`}
        role="dialog"
        aria-modal="true"
        aria-label={props.label}
        tabIndex={-1}
        ref={panel}
      >
        <header>
          <h1>{props.title}</h1>
          <button onClick={onClose} aria-label="Close">
            <Icon name="cancel" />
          </button>
        </header>
        <div className="screen-content">{props.children}</div>
        {props.footer && <footer>{props.footer}</footer>}
      </div>
    </div>
  );
}

/** Asks before doing something that can't be undone. */
export function Confirm(props: {
  title: string;
  children: ReactNode;
  action: string;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  return (
    <Dialog
      title={props.title}
      label={props.title}
      onClose={props.onCancel}
      footer={
        <>
          <button onClick={props.onCancel}>Cancel</button>
          <button
            className="stop"
            onClick={() => {
              props.onConfirm();
              props.onCancel();
            }}
          >
            {props.action}
          </button>
        </>
      }
    >
      {props.children}
    </Dialog>
  );
}
