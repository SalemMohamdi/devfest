// utils/ops.js — small pure helpers for the operational screens (dashboard, forecasts, wall).
// Everything works on the API's own fields: no value is invented here.
// Timestamps are "…+01:00" strings with the same offset, so string order = time order.
import { fr, num } from "../i18n/fr.js";
import { addHours } from "./time.js";

export const PRIORITY_ORDER = { haute: 0, moyenne: 1, basse: 2 };

/** Whole transactions: 4060.4 -> "4 060". */
export const tx = (v) => (v == null ? fr.common.none : num(Math.round(v)));

/** +12,3 % / −4 % ; null -> "—". */
export function signedPct(pct, digits = 0) {
  if (pct == null || !Number.isFinite(pct)) return fr.common.none;
  const f = 10 ** digits;
  const r = Math.round(pct * f) / f;
  return `${r > 0 ? "+" : r < 0 ? "−" : ""}${new Intl.NumberFormat("fr-FR").format(Math.abs(r))} %`;
}

export const pctChange = (value, ref) => (value != null && ref ? (value / ref - 1) * 100 : null);

/** True when [aStart, aEnd] and [bStart, bEnd] overlap. */
export const overlaps = (aStart, aEnd, bStart, bEnd) => aStart <= bEnd && aEnd >= bStart;

/** Latest observed hour with a value, and the same hour one week earlier (null if that hour is a gap). */
export function lastObserved(history) {
  const pts = history?.points ?? [];
  for (let i = pts.length - 1; i >= 0; i--) {
    if (pts[i].value != null) {
      const weekBefore = addHours(pts[i].ts, -168);
      const ref = pts.find((p) => p.ts === weekBefore)?.value ?? null;
      return { ts: pts[i].ts, value: pts[i].value, ref };
    }
  }
  return null;
}

/** Forecast points inside the first `hours` hours after the origin. */
export const forecastWindow = (forecast, hours) => (forecast?.points ?? []).filter((p) => p.lead <= hours);

export const sumOf = (points, key) => points.reduce((s, p) => s + (p[key] ?? 0), 0);

/** Peak periods = the alerts of the latest run (same peak rule as the chart), not replaced, inside the window.
 *  channel "ALL" keeps every channel and the bank totals; otherwise only that channel. Sorted by time. */
export function upcomingPeaks(alerts, { channel, asOf, hours }) {
  const until = asOf ? addHours(asOf, hours) : null;
  return (alerts ?? [])
    .filter((a) => a.status !== "remplacee")
    .filter((a) => channel === "ALL" || a.channel === channel)
    .filter((a) => !until || a.start <= until)
    .sort((a, b) => (a.start < b.start ? -1 : a.start > b.start ? 1 : PRIORITY_ORDER[a.priority] - PRIORITY_ORDER[b.priority]));
}

/** Readable name of the model that produced a run (never the raw version string). */
export function modelName(model, isMock = false) {
  if (isMock) return fr.ui.model.mock;
  const m = String(model ?? "").toLowerCase();
  if (m.includes("catboost")) return m.includes("replay") ? fr.ui.model.catboostReplay : fr.ui.model.catboost;
  if (m.includes("replay")) return fr.ui.model.replay;
  if (m.includes("lightgbm") || m.includes("ml9") || m.includes("selection")) return fr.ui.model.lightgbm;
  return fr.ui.model.baseline;
}

/** Day-by-day totals of forecast points: [{ day, yhat, normal, peakHours, observed }]. */
export function dailyTotals(points) {
  const days = new Map();
  for (const p of points) {
    const day = p.ts.slice(0, 10);
    const d = days.get(day) ?? { day, yhat: 0, normal: 0, peakHours: 0, hours: 0, observed: null };
    d.yhat += p.yhat ?? 0;
    d.normal += p.normal ?? 0;
    d.peakHours += p.is_peak ? 1 : 0;
    d.hours += 1;
    if (p.observed != null) d.observed = (d.observed ?? 0) + p.observed;
    days.set(day, d);
  }
  return [...days.values()];
}

/** Expected peak volume (tx/h) of an alert. The alert engine writes it at the start of `reason`
 *  ("Prévision max 1 600 tx/h, +60 % vs niveau habituel…"); null if absent. */
export function peakVolume(alert) {
  const m = /Prévision(?: max)? ([\d\s  ]+) tx\/h/.exec(alert?.reason ?? "");
  return m ? Number(m[1].replace(/[\s  ]/g, "")) : null;
}

/** Linked event ids of an alert, whatever the shape (API: list; older data: "A,B"). */
export const linkedIds = (alert) =>
  Array.isArray(alert?.linked_event_ids) ? alert.linked_event_ids : String(alert?.linked_event_ids ?? "").split(",").filter(Boolean);

// The API appends linked event IDs to the reason. The UI shows these events as separate links.
export const alertReason = (alert) => (alert.reason ?? "").split(/\s*;\s*lié à\s*:?\s*/i, 1)[0];
