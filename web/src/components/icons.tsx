/** A few line icons. They are decoration next to a text, so screen readers skip them. */

const PATHS = {
  chart: "M4 20h16M6.500 16v-4M12 16V6m5.500 10v-7",
  chat: "M5 5h14v10h-8l-4 4v-4H5V5Z",
  folder: "M4 6h5l2 2h9v11H4V6Z",
  plus: "M12 5v14M5 12h14",
  mic: "M12 3a3 3 0 0 0-3 3v5a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3ZM6 11a6 6 0 0 0 12 0M12 17v4",
  clip: "m20 11-8.500 8.500a5 5 0 0 1-7-7L13 4a3.300 3.300 0 0 1 4.700 4.700l-8.500 8.400a1.700 1.700 0 0 1-2.400-2.300L14.500 7",
  camera: "M4 8h3.500L9 5.500h6L16.500 8H20v11H4V8Zm8 2.500a3 3 0 1 0 0 6 3 3 0 0 0 0-6Z",
  send: "M12 19V5m-6 6 6-6 6 6",
  stop: "M7 7h10v10H7V7Z",
  clock: "M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16Zm0 4v4l3 2",
  done: "m5 12.500 4.500 4.500L19 7.500",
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
