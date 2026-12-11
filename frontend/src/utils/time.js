// utils/time.js — timestamps are ALWAYS "YYYY-MM-DDTHH:MM:SS+01:00" (Africa/Algiers, no DST). CLAUDE.md §7.4.
// Never use the browser's local time: every helper works in UTC and adds the fixed +1h offset by hand,
// so a laptop set to Paris, Montréal or UTC shows the same thing.
// Display formats (05/11/2026 10:00) live in i18n/fr.js (fmtDateTime, fmtPeriod).

const OFFSET_MS = 60 * 60 * 1000; // +01:00
const pad = (n) => String(n).padStart(2, "0");

/** Absolute time (ms since epoch) -> "2026-11-05T10:00:00+01:00". */
export function toIso(ms) {
  const d = new Date(ms + OFFSET_MS); // read with getUTC* = Algiers wall-clock time
  return (
    `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}` +
    `T${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}:${pad(d.getUTCSeconds())}+01:00`
  );
}

/** "2026-11-05T10:00:00+01:00" -> ms since epoch. Throws on anything else (naive dates are bugs). */
export function parseIso(iso) {
  if (typeof iso !== "string" || !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?([+-]\d{2}:\d{2}|Z)$/.test(iso)) {
    throw new Error(`Not an ISO 8601 timestamp with offset: ${iso}`);
  }
  return Date.parse(iso);
}

/** addHours("2026-11-05T23:00:00+01:00", 2) -> "2026-11-06T01:00:00+01:00" */
export function addHours(iso, hours) {
  return toIso(parseIso(iso) + hours * OFFSET_MS);
}

/** addDays(iso, -14) */
export function addDays(iso, days) {
  return addHours(iso, days * 24);
}

/** "2026-11-05" (+ optional "HH:MM") from a date picker -> "2026-11-05T10:00:00+01:00". */
export function fromDateInput(date, time = "00:00") {
  return `${date}T${time.length === 5 ? time + ":00" : time}+01:00`;
}

/** "2026-11-05T10:00:00+01:00" -> "2026-11-05" (for date inputs). Pure string slicing. */
export function dateOnly(iso) {
  return iso ? iso.slice(0, 10) : "";
}

/** "2026-11-05T10:00:00+01:00" -> "10:00". */
export function timeOnly(iso) {
  return iso ? iso.slice(11, 16) : "";
}

export function forecastStartParams(startAt) {
  return startAt ? { start_date: dateOnly(startAt), start_hour: Number(startAt.slice(11, 13)) } : {};
}

/** Day of week in Algiers time, 0 = Sunday … 5 = Friday (the weekly low), 6 = Saturday. */
export function dayOfWeek(iso) {
  return new Date(parseIso(iso) + OFFSET_MS).getUTCDay();
}

/** Start of the Algiers day: "2026-11-05T10:00:00+01:00" -> "2026-11-05T00:00:00+01:00". */
export function startOfDay(iso) {
  return `${dateOnly(iso)}T00:00:00+01:00`;
}

/** Compare two ISO strings in time order (they all share +01:00, so string order works too). */
export function compareIso(a, b) {
  return parseIso(a) - parseIso(b);
}
