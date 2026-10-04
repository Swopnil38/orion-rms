export interface Window {
  start: string; // HH:MM
  end: string; // HH:MM
}

export type WeekWindows = Window[][]; // index 0 = Monday

/** API rows ("HH:MM:SS") grouped into seven weekday lists, each sorted by start. */
export function fromRows(rows: readonly { weekday: number; start_time: string; end_time: string }[]): WeekWindows {
  const week: WeekWindows = Array.from({ length: 7 }, () => []);
  for (const r of rows) {
    if (r.weekday >= 0 && r.weekday <= 6)
      week[r.weekday].push({ start: r.start_time.slice(0, 5), end: r.end_time.slice(0, 5) });
  }
  for (const day of week) day.sort((a, b) => a.start.localeCompare(b.start));
  return week;
}

export function toRows(week: WeekWindows): { weekday: number; start_time: string; end_time: string }[] {
  return week.flatMap((windows, weekday) => windows.map((w) => ({ weekday, start_time: w.start, end_time: w.end })));
}

/**
 * Problems per window, keyed "day-index": a window must end after it starts (the API has no
 * overnight windows) and must not overlap another window on the same day.
 */
export function validateWeek(week: WeekWindows): Map<string, "order" | "overlap" | "empty"> {
  const problems = new Map<string, "order" | "overlap" | "empty">();
  week.forEach((windows, day) => {
    windows.forEach((w, i) => {
      if (!w.start || !w.end) problems.set(`${day}-${i}`, "empty");
      else if (w.end <= w.start) problems.set(`${day}-${i}`, "order");
    });
    const sorted = windows.map((w, i) => ({ ...w, i })).filter((w) => w.start && w.end && w.end > w.start);
    sorted.sort((a, b) => a.start.localeCompare(b.start));
    for (let k = 1; k < sorted.length; k++) {
      if (sorted[k].start < sorted[k - 1].end) problems.set(`${day}-${sorted[k].i}`, "overlap");
    }
  });
  return problems;
}
