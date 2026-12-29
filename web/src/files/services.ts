/** What the numbers of the free services mean. */

import type { Meter } from "./contract";

export type Level = "fine" | "close" | "used_up";

/** From here on the page warns. */
const CLOSE = 0.8;
const DAY = 86_400_000;

export function levelOf({ used, limit }: Meter): Level | null {
  if (used === null) return null;
  if (used >= limit) return "used_up";
  return used >= limit * CLOSE ? "close" : "fine";
}

export const isDaily = ({ since, resets }: Meter) =>
  since !== null && resets !== null && Date.parse(resets) - Date.parse(since) <= DAY;

/**
 * When a monthly limit is used up if everything goes on as until now. Null if it lasts, and in the first days, because one busy day
 * says nothing about a month.
 */
export function runsOut({ used, limit, since, resets }: Meter, now: number): Date | null {
  if (!used || used >= limit || !since || !resets) return null;
  const [start, end] = [Date.parse(since), Date.parse(resets)];
  const passed = now - start;
  if (end - start < 7 * DAY || passed < 3 * DAY) return null;
  const last = start + (passed * limit) / used;
  return last < end ? new Date(last) : null;
}
