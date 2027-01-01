// Line icons on a 24 by 24 grid, drawn in the colour of the text beside them.
const PATHS = {
  mission: "M12 5a7 7 0 1 0 0 14 7 7 0 0 0 0-14ZM12 2v5M12 17v5M2 12h5M17 12h5",
  document: "M6 2h8l4 4v16H6ZM14 2v4h4M9 11h6M9 15h6",
  intel: "M4 3h16v18H4ZM8 17v-4M12 17V7M16 17v-7",
  layers: "M12 3 2 8.5 12 14l10-5.5ZM3 13l9 5 9-5M3 17l9 5 9-5",
  settings:
    "M12 8.5a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7ZM12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9 7 7M17 17l2.1 2.1M4.9 19.1 7 17M17 7l2.1-2.1",
  folder: "M3 20V5h6l2 3h9v3M3 20l3-9h16l-3 9Z",
  save: "M4 3h13l3 3v15H4ZM8 3v6h8V3M8 21v-7h8v7",
  reload: "M20 12a8 8 0 1 1-2.5-5.8M20 3v5h-5",
  help: "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20ZM9 9a3 3 0 1 1 4.2 2.8c-.8.4-1.2 1-1.2 2.2M12 17v.5",
  people:
    "M9 4a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7ZM2 20c0-4 3-6 7-6s7 2 7 6M16 4.5a3.5 3.5 0 0 1 0 6.5M18 14.5c2.5 .8 4 2.5 4 5.5",
  calendar: "M3 5h18v16H3ZM3 10h18M8 2v5M16 2v5",
  sun: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8ZM12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5 19 19M5 19l1.5-1.5M17.5 6.5 19 5",
  moon: "M20 14.5A8.5 8.5 0 1 1 9.5 4a7 7 0 0 0 10.5 10.5Z",
  cloud: "M7 19a5 5 0 1 1 .8-9.9 6 6 0 0 1 11.4 2A4 4 0 0 1 18 19Z",
  rain: "M7 15a4.5 4.5 0 1 1 .8-8.9 6 6 0 0 1 11.4 2A3.5 3.5 0 0 1 18 15M8 18l-1 3M12.5 18l-1 3M17 18l-1 3",
  storm:
    "M7 15a4.5 4.5 0 1 1 .8-8.9 6 6 0 0 1 11.4 2A3.5 3.5 0 0 1 18 15M13 12l-3 5h4l-3 5",
  fog: "M4 7h16M2 12h14M19 12h3M5 17h15",
  budget:
    "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20ZM15 8.5c-.5-1-1.6-1.5-3-1.5-1.8 0-3 .8-3 2.3 0 3.2 6 1.8 6 5 0 1.6-1.3 2.5-3 2.5-1.5 0-2.7-.6-3.2-1.8M12 5v14",
  play: "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20ZM10 8l6 4-6 4Z",
  aircraft:
    "M21 3c-1.5-1-3 0-4.5 1.5L13 8 5 6 3.5 7.5 10 11l-3.5 3.5L4 14l-1 1 4 2 2 4 1-1-.5-2.5L13 14l3.5 6.5L18 19l-2-8 3.5-3.5C21 6 22 4.5 21 3Z",
  package: "M12 2 3 7v10l9 5 9-5V7ZM3 7l9 5 9-5M12 12v10M7.5 4.5l9 5",
  info: "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20ZM12 11v6M12 7v.5",
  edit: "M4 20l1-5L16 4l4 4L9 19ZM13.5 6.5l4 4",
  clone: "M8 8h13v13H8ZM16 8V3H3v13h5",
  cancel: "M5 5l14 14M19 5 5 19",
  pointer: "M6 3l13 9-6 1.5L10 20Z",
  ruler:
    "M4 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4ZM9.5 10a2 2 0 1 0 0-4 2 2 0 0 0 0 4ZM14.5 16a2 2 0 1 0 0-4 2 2 0 0 0 0 4ZM20 8a2 2 0 1 0 0-4 2 2 0 0 0 0 4ZM5 15.2 8.5 9.8M11 9.3l2 3.2M15.5 12.3 19 7.7",
  check: "M4 13l5 5L20 6",
  server: "M3 4h18v7H3ZM3 13h18v7H3ZM7 7.5h.5M7 16.5h.5M11 7.5h6M11 16.5h6",
};

export type IconName = keyof typeof PATHS;

export function Icon(props: { name: IconName }) {
  return (
    <svg
      className="icon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={PATHS[props.name]} />
    </svg>
  );
}

export function DiscordIcon() {
  return (
    <svg className="icon" viewBox="0 0 24 24" fill="currentColor" aria-hidden>
      <path
        fillRule="evenodd"
        d="M8.5 4.5 9 5.6a14 14 0 0 1 6 0l.5-1.1c1.5.2 3 .7 4.2 1.4C21.6 9 22.4 12.6 22 16.7a16 16 0 0 1-5 2.6l-1.1-1.8 1.6-.8-.4-.3a11.5 11.5 0 0 1-10.2 0l-.4.3 1.6.8L7 19.3a16 16 0 0 1-5-2.6C1.6 12.6 2.4 9 4.3 5.9a13 13 0 0 1 4.2-1.4ZM8.7 10.5c-1 0-1.8.9-1.8 2s.8 2 1.8 2 1.8-.9 1.8-2-.8-2-1.8-2Zm6.6 0c-1 0-1.8.9-1.8 2s.8 2 1.8 2 1.8-.9 1.8-2-.8-2-1.8-2Z"
      />
    </svg>
  );
}

export function Logo() {
  return (
    <div className="logo">
      <svg viewBox="0 0 48 44" aria-hidden="true">
        <defs>
          <linearGradient id="logo-blue" x1="0" y1="1" x2="1" y2="0">
            <stop offset="0" stopColor="#1b5e9e" />
            <stop offset="1" stopColor="#6fc0ff" />
          </linearGradient>
        </defs>
        <path
          fill="url(#logo-blue)"
          d="M46 1C36 4 28 10 22 17L8 17l-4 5 12 2-5 7-8 1-2 4 9 2 4 5 4-3 0-7 6-5 4 12 5-4-1-14C38 16 43 9 46 1Z"
        />
        <path fill="#0b141d" d="M37 8c-3 1-5 3-6 5 3 0 5-2 6-5Z" />
      </svg>
      <span>
        DCS
        <br />
        RECKONING
      </span>
    </div>
  );
}
