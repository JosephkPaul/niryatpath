/** A few line icons. They are decoration next to a text, so screen readers skip them. */

const PATHS = {
  search: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14Zm5 12 4 4",
  check: "M12 3 4 6v6c0 5 3.500 7.500 8 9 4.500-1.500 8-4 8-9V6l-8-3Zm-3.500 9 2.500 2.500 4.500-5",
  coins: "M9 5a5 5 0 1 0 0 10A5 5 0 0 0 9 5Zm6.500 4.300A5 5 0 1 1 10.300 17.500",
  chart: "M4 20h16M6.500 16v-4M12 16V6m5.500 10v-7",
  chat: "M5 5h14v10h-8l-4 4v-4H5V5Z",
  folder: "M4 6h5l2 2h9v11H4V6Z",
  plus: "M12 5v14M5 12h14",
  close: "m6 6 12 12M18 6 6 18",
  up: "M7 11v9H4v-9h3Zm0 1 4-8c1.500 0 2.500 1 2 3l-.500 3H18c1.500 0 2.300 1.200 2 2.500l-1.200 5c-.300 1-1 1.500-2 1.500H7",
  down: "M7 13V4H4v9h3Zm0-1 4 8c1.500 0 2.500-1 2-3l-.500-3H18c1.500 0 2.300-1.200 2-2.500l-1.200-5c-.300-1-1-1.500-2-1.500H7",
} as const;

export type IconName = keyof typeof PATHS;

export function Icon({ name }: { name: IconName }) {
  return (
    <svg className="icon" viewBox="0 0 24 24" aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  );
}

export function Logo() {
  return (
    <svg className="logo" viewBox="0 0 32 32" aria-hidden="true">
      <path d="M5 24c7 0 6-15 13-15h7" />
      <path d="m21 4 5 5-5 5" />
      <circle cx="5" cy="24" r="3.500" />
    </svg>
  );
}
