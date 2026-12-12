// ForecastChart — the centrepiece: observed history flowing into the forecast, for one series (bank × channel).
//   - dark line          : observed volume (null = feed gap -> the line breaks, it is never drawn as 0)
//   - blue line + band   : forecast inside its 80 % uncertainty band (an estimate, never a certainty)
//   - grey dashed line   : usual level for that hour of the week
//   - tinted zone        : everything right of "Maintenant" is a prediction
//   - red dots           : forecast hours (or days) covered by an alert
//   - shaded areas       : events in the window, coloured by status
// Daily mode sums each day (no band: quantiles cannot be added).
// Timestamps stay "…+01:00" strings: the x axis is a category axis, never the browser's local time.
import { useMemo } from "react";
import { Paper, Stack, Text, useComputedColorScheme, useMantineTheme } from "@mantine/core";
import {
  Area, CartesianGrid, ComposedChart, Legend, Line, ReferenceArea, ReferenceDot, ReferenceLine, ResponsiveContainer,
  Tooltip, XAxis, YAxis,
} from "recharts";
import { colors, fmtDateTime, fr, label } from "../i18n/fr.js";
import { brand } from "../theme.js";
import { overlaps, pctChange, signedPct, tx } from "../utils/ops.js";

const hourOf = (iso) => `${iso.slice(0, 13)}:00:00+01:00`; // floor to the hour, string only
const ddmm = (iso) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;
const hhmm = (iso) => `${iso.slice(11, 13)}h`;

/** Merge history + forecast points into one row per hour. */
function hourlyRows(history, points) {
  const rows = new Map();
  const row = (ts) => {
    if (!rows.has(ts)) rows.set(ts, { ts });
    return rows.get(ts);
  };
  for (const p of history?.points ?? []) row(p.ts).observed = p.value;
  for (const p of points) {
    const r = row(p.ts);
    r.yhat = p.yhat;
    r.band = p.lo != null && p.hi != null ? [p.lo, p.hi] : null;
    r.lo = p.lo;
    r.hi = p.hi;
    r.normal = p.normal;
    r.peak = p.is_peak;
    r.scenario = p.scenario_yhat ?? null;
    if (p.observed != null) r.observed = p.observed; // replay mode
  }
  return [...rows.values()].sort((a, b) => (a.ts < b.ts ? -1 : 1));
}

/** One row per day. Observed total only for complete days (a day with a feed gap shows no total). */
function dailyRows(history, points) {
  const days = new Map();
  const day = (ts) => {
    const k = `${ts.slice(0, 10)}T00:00:00+01:00`;
    if (!days.has(k)) days.set(k, { ts: k, obsSum: 0, obsHours: 0, gap: false, yhat: null, normal: null, peakHours: 0, forecastHours: 0 });
    return days.get(k);
  };
  const observations = new Map((history?.points ?? []).map((p) => [p.ts, p.value]));
  for (const p of points) {
    const d = day(p.ts);
    d.yhat = (d.yhat ?? 0) + (p.yhat ?? 0);
    d.normal = (d.normal ?? 0) + (p.normal ?? 0);
    d.peakHours += p.is_peak ? 1 : 0;
    d.forecastHours += 1;
    if (p.observed != null) observations.set(p.ts, p.observed);
  }
  for (const [ts, value] of observations) {
    const d = day(ts);
    if (value == null) d.gap = true;
    else {
      d.obsSum += value;
      d.obsHours += 1;
    }
  }
  return [...days.values()]
    .sort((a, b) => (a.ts < b.ts ? -1 : 1))
    .map((d) => ({ ...d, observed: !d.gap && d.obsHours === 24 ? d.obsSum : null, peak: d.peakHours > 0 }));
}

function ChartTooltip({ active, payload, events, daily }) {
  if (!active || !payload?.length) return null;
  const r = payload[0].payload;
  const evs = daily ? [] : events.filter((e) => overlaps(hourOf(e.start), hourOf(e.end), r.ts, r.ts)).slice(0, 3);
  const gap = pctChange(r.yhat, r.normal);
  return (
    <Paper withBorder shadow="sm" p="xs" radius="sm" maw={290}>
      <Stack gap={2}>
        <Text size="xs" fw={600}>
          {daily ? fmtDateTime(r.ts).slice(0, 10) : fmtDateTime(r.ts)}
          {daily && r.forecastHours > 0 && r.forecastHours < 24 ? ` (${r.forecastHours} h)` : ""}
        </Text>
        {r.alerts?.length > 0 ? (
          <>
            <Text size="xs" fw={700} c="satim.7">
              {fr.alert.count(r.alerts.length)} · {fr.alert.title}
            </Text>
            {r.alerts.slice(0, 3).map((a) => (
              <Text key={`${a.bank_id}-${a.channel}-${a.start}`} size="xs" c="dimmed">
                {a.bank_id} · {a.channel ? label("channelsShort", a.channel) : fr.alert.bankTotal} · {fr.alert.priority[a.priority]}
                {a.capacity_pct != null && ` · ${fr.ui.chart.alertCapacity(a.capacity_pct)}`}
              </Text>
            ))}
          </>
        ) : r.peak && (
          <Text size="xs" fw={700} c={brand.forecast}>
            {daily ? `${fr.ui.chart.peakTip} · ${r.peakHours} h` : fr.ui.chart.peakTip}
          </Text>
        )}
        {r.observed != null && (
          <Text size="xs">
            {fr.forecast.observed} : <b>{tx(r.observed)}</b>
          </Text>
        )}
        {r.yhat != null && (
          <>
            <Text size="xs" c={brand.forecast}>
              {fr.forecast.forecast} : <b>{tx(r.yhat)}</b> ({signedPct(gap)} {fr.ui.chart.vsNormal})
            </Text>
            {!daily && r.lo != null && (
              <Text size="xs" c="dimmed">
                {fr.forecast.band} : {tx(r.lo)} – {tx(r.hi)}
              </Text>
            )}
            <Text size="xs" c="dimmed">
              {fr.forecast.normal} : {tx(r.normal)}
            </Text>
          </>
        )}
        {r.scenario != null && (
          <Text size="xs" c="orange.8">
            {fr.forecast.scenario} : {tx(r.scenario)}
          </Text>
        )}
        {evs.map((e) => (
          <Text key={e.event_id} size="xs" c="dimmed" lineClamp={1}>
            • {e.title}
          </Text>
        ))}
      </Stack>
    </Paper>
  );
}

export default function ForecastChart({ history, forecast, events = [], hours = 168, daily = false, height = 360 }) {
  const theme = useMantineTheme();
  // Axis, grid and observed-line colors follow the color scheme (the wall screen is dark).
  const dark = useComputedColorScheme("light") === "dark";
  const ink = dark ? brand.wallText : brand.ink;
  const axis = dark ? brand.wallMuted : brand.muted;
  const grid = dark ? brand.wallLine : brand.line;
  const points = useMemo(() => (forecast?.points ?? []).filter((p) => p.lead <= hours), [forecast, hours]);
  const alertWindows = forecast?.alert_windows;
  const rows = useMemo(() => {
    const volumes = daily ? dailyRows(history, points) : hourlyRows(history, points);
    const windows = (alertWindows ?? []).filter((a) => a.start <= points.at(-1)?.ts);
    if (!windows.length) return volumes;
    const key = daily ? (ts) => ts.slice(0, 10) : (ts) => ts;
    return volumes.map((r) => {
      if (r.yhat == null) return r;
      const slot = key(r.ts);
      const alerts = windows.filter((a) => overlaps(key(a.start), key(a.end), slot, slot));
      return { ...r, alerts, alertYhat: alerts.length ? r.yhat : null };
    });
  }, [daily, history, points, alertWindows]);
  const hasScenario = !daily && rows.some((r) => r.scenario != null);
  const hasAlerts = rows.some((r) => r.alertYhat != null);

  if (!rows.length) {
    return (
      <Text size="sm" c="dimmed" ta="center" py="xl">
        {fr.ui.chart.noData}
      </Text>
    );
  }
  const first = rows[0].ts;
  const last = rows[rows.length - 1].ts;
  const firstForecast = rows.find((r) => r.yhat != null)?.ts;
  const asOf = forecast?.as_of ? (daily ? null : hourOf(forecast.as_of)) : null;
  const shortRange = !daily && hours <= 24;
  const ticks = daily
    ? rows.map((r) => r.ts)
    : rows.filter((r) => (shortRange ? Number(r.ts.slice(11, 13)) % 6 === 0 : r.ts.slice(11, 13) === "00")).map((r) => r.ts);
  const tickFmt = daily || !shortRange ? ddmm : (ts) => (ts.slice(11, 13) === "00" ? ddmm(ts) : hhmm(ts));

  // The highest flagged peak gets a label, so the next big peak is visible without hovering.
  const top = rows.filter((r) => r.peak && r.yhat != null).sort((a, b) => b.yhat - a.yhat)[0];
  const topColor = top?.alerts?.length ? brand.peak : brand.forecast;

  const statusColor = (s) => theme.colors[colors.eventStatus[s] ?? "gray"][4];

  return (
    <ResponsiveContainer width="100%" height={height}>
      <ComposedChart data={rows} margin={{ top: 26, right: 16, bottom: 0, left: 4 }}>
        <CartesianGrid stroke={grid} vertical={false} />
        <XAxis dataKey="ts" ticks={ticks} tickFormatter={tickFmt} interval="preserveStartEnd" minTickGap={16}
               fontSize={11} stroke={axis} />
        <YAxis tickFormatter={(v) => tx(v)} width={64} fontSize={11} stroke={axis} />
        <Tooltip content={<ChartTooltip events={events} daily={daily} />} />
        <Legend verticalAlign="bottom" height={28} iconSize={10} wrapperStyle={{ fontSize: 12 }} />

        {firstForecast && (
          <ReferenceArea x1={firstForecast} x2={last} fill={brand.forecastZone} stroke="none" ifOverflow="hidden"
                         label={{ value: fr.ui.forecastZone, position: "insideTopRight", fontSize: 11, fill: brand.forecast }} />
        )}
        {firstForecast && first < firstForecast && (
          <ReferenceArea x1={first} x2={firstForecast} fill="transparent" stroke="none" ifOverflow="hidden"
                         label={{ value: fr.ui.history, position: "insideTopLeft", fontSize: 11, fill: axis }} />
        )}

        {!daily &&
          events.map((e) => {
            const x1 = hourOf(e.start) < first ? first : hourOf(e.start);
            const x2 = hourOf(e.end) > last ? last : hourOf(e.end);
            if (!(x1 <= x2 && x1 <= last && x2 >= first)) return null;
            return (
              <ReferenceArea key={e.event_id} x1={x1} x2={x2} fill={statusColor(e.status)} fillOpacity={0.07}
                             stroke="none" ifOverflow="hidden" />
            );
          })}

        {asOf && asOf >= first && asOf <= last && (
          <ReferenceLine x={asOf} stroke={ink} strokeDasharray="4 3"
                         label={{ value: fr.ui.now, position: "top", fontSize: 11, fill: ink }} />
        )}

        {!daily && (
          <Area dataKey="band" name={fr.forecast.band} fill={brand.band} stroke="none" isAnimationActive={false}
                connectNulls={false} legendType="square" />
        )}
        <Line dataKey="normal" name={fr.forecast.normal} stroke={theme.colors.gray[5]} strokeDasharray="5 4" dot={false}
              strokeWidth={1} isAnimationActive={false} />
        <Line dataKey="observed" name={fr.forecast.observed} stroke={ink} dot={daily ? { r: 2 } : false}
              strokeWidth={1.6} connectNulls={false} isAnimationActive={false} />
        {hasScenario && (
          <Line dataKey="scenario" name={fr.forecast.scenario} stroke={theme.colors.orange[6]} strokeDasharray="6 3"
                dot={false} strokeWidth={1.5} isAnimationActive={false} />
        )}
        <Line dataKey="yhat" name={fr.forecast.forecast} stroke={brand.forecast} dot={false} activeDot={{ r: 4 }}
              strokeWidth={2} isAnimationActive={false} />
        {hasAlerts && (
          <Line dataKey="alertYhat" name={fr.ui.chart.alerts} legendType="circle" stroke={brand.peak} strokeWidth={0}
                dot={{ r: 4, fill: brand.peak, stroke: "white", strokeWidth: 1.25, className: "tf-forecast-alert-dot" }}
                activeDot={false} isAnimationActive={false} />
        )}

        {top && (
          <ReferenceDot x={top.ts} y={top.yhat} r={6} fill={topColor} stroke="white" strokeWidth={2}
                        label={{ value: `${fr.ui.chart.peakShort} ${signedPct(pctChange(top.yhat, top.normal))}`, position: "top",
                                 fontSize: 11, fontWeight: 700, fill: topColor }} />
        )}
      </ComposedChart>
    </ResponsiveContainer>
  );
}
