export type ThreadGroupLabel =
  | "Today"
  | "Yesterday"
  | "Previous 7 Days"
  | "Previous 30 Days"
  | "Older";

export const THREAD_GROUP_ORDER: readonly ThreadGroupLabel[] = [
  "Today",
  "Yesterday",
  "Previous 7 Days",
  "Previous 30 Days",
  "Older",
] as const;

export interface TimestampedThread {
  id: string;
  updatedAt: string;
}

export interface ThreadGroup<T extends TimestampedThread> {
  label: ThreadGroupLabel;
  threads: T[];
}

const MS_PER_DAY = 86_400_000;

function getLocalTimeZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

/**
 * Convert a Date into an integer calendar-day index in the given IANA timezone.
 * Subtracting two day indices avoids DST, midnight, month, and year boundary errors.
 */
function getCalendarDayIndex(date: Date, timeZone: string): number {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(date);

  const year = Number(parts.find((p) => p.type === "year")?.value);
  const month = Number(parts.find((p) => p.type === "month")?.value);
  const day = Number(parts.find((p) => p.type === "day")?.value);
  return Math.floor(Date.UTC(year, month - 1, day) / MS_PER_DAY);
}

/**
 * Classify a conversation timestamp into its relative date bucket using local calendar days.
 */
export function getThreadGroupLabel(
  isoTimestamp: string,
  now: Date = new Date(),
  timeZone: string = getLocalTimeZone(),
): ThreadGroupLabel {
  const parsedMs = Date.parse(isoTimestamp);
  if (Number.isNaN(parsedMs)) {
    return "Older";
  }

  const todayIdx = getCalendarDayIndex(now, timeZone);
  const itemIdx = getCalendarDayIndex(new Date(parsedMs), timeZone);
  const diffDays = todayIdx - itemIdx;

  if (diffDays <= 0) return "Today";
  if (diffDays === 1) return "Yesterday";
  if (diffDays <= 7) return "Previous 7 Days";
  if (diffDays <= 30) return "Previous 30 Days";
  return "Older";
}

/**
 * Group threads into fixed chronological date sections, sorted newest-first inside each group.
 * Empty groups are omitted.
 */
export function groupThreadsByDate<T extends TimestampedThread>(
  threads: readonly T[],
  now: Date = new Date(),
  timeZone: string = getLocalTimeZone(),
): ThreadGroup<T>[] {
  const buckets = new Map<ThreadGroupLabel, T[]>();
  for (const label of THREAD_GROUP_ORDER) {
    buckets.set(label, []);
  }

  for (const thread of threads) {
    const label = getThreadGroupLabel(thread.updatedAt, now, timeZone);
    buckets.get(label)!.push(thread);
  }

  const result: ThreadGroup<T>[] = [];
  for (const label of THREAD_GROUP_ORDER) {
    const items = buckets.get(label)!;
    if (items.length === 0) continue;
    items.sort((a, b) => {
      const ta = Date.parse(a.updatedAt);
      const tb = Date.parse(b.updatedAt);
      const va = Number.isNaN(ta) ? -Infinity : ta;
      const vb = Number.isNaN(tb) ? -Infinity : tb;
      return vb - va;
    });
    result.push({ label, threads: items });
  }
  return result;
}

/**
 * Format a conversation timestamp with day of week, date, and local time.
 * Example: "Sun, 27 Dec 2026, 12:19 pm"
 */
export function formatThreadDateTime(
  isoTimestamp: string,
  options?: { timeZone?: string; locale?: string },
): string {
  const parsedMs = Date.parse(isoTimestamp);
  if (Number.isNaN(parsedMs)) {
    return "Unknown date";
  }
  const timeZone = options?.timeZone ?? getLocalTimeZone();
  return new Intl.DateTimeFormat(options?.locale, {
    timeZone,
    weekday: "short",
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(parsedMs));
}
