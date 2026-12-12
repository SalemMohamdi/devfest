// ForecastChart — the centrepiece: observed history flowing into the forecast, for one series (bank × channel).
//   - dark line          : observed volume (null = feed gap -> the line breaks, it is never drawn as 0)
//   - blue line + band   : forecast inside its 80 % uncertainty band (an estimate, never a certainty)
//   - grey dashed line   : usual level for that hour of the week
//   - tinted zone        : everything right of "Maintenant" is a prediction
//   - red dots           : hours flagged "Pic de volume attendu"; the highest one is labelled
//                          (alertDots: every hour where at least one bank x channel series of the total reaches
//                           the alert rule, legend "Alertes prévues", as on the Model page's replay chart)
//   - shaded areas       : events in the window, coloured by status
// Daily mode sums each day (no band: quantiles cannot be added).
// Timestamps stay "…+01:00" strings: the x axis is a category axis, never the browser's local time.
import { useMemo } from "react";
import { Paper, Stack, Text, useComputedColorScheme, useMantineTheme } from "@mantine/core";
import {
  Area, CartesianGrid, ComposedChart, Legend, Line, ReferenceArea, ReferenceDot, ReferenceLine, ResponsiveContainer,
  Tooltip, XAxis, YAxis,
} from "recharts";
import { colors, fmtDateTime, fr } from "../i18n/fr.js";
import { brand } from "../theme.js";
import { overlaps, pctChange, signedPct, tx } from "../utils/ops.js";

const hourOf = (iso) => `${iso.slice(0, 13)}:00:00+01:00`; // floor to the hour, string only
const ddmm = (iso) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;
const hhmm = (iso) => `${iso.slice(11, 13)}h`;

function visiblePeriod(start, end, first, last) {
  const x1 = hourOf(start) < first ? first : hourOf(start);
  const x2 = hourOf(end) > last ? last : hourOf(end);
  return x1 <= x2 ? [x1, x2] : null;
}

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
    r.alerts = p.alert_series ?? (p.is_peak ? 1 : 0);
    r.alertY = r.alerts > 0 ? p.yhat : null;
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
    if (!days.has(k)) days.set(k, { ts: k, obsSum: 0, obsHours: 0, gap: false, yhat: null, normal: null, peakHours: 0 });
    return days.get(k);
  };
  for (const p of history?.points ?? []) {
    const d = day(p.ts);
    if (p.value == null) d.gap = true;
    else {
      d.obsSum += p.value;
      d.obsHours += 1;
    }
  }
  for (const p of points) {
    const d = day(p.ts);
    d.yhat = (d.yhat ?? 0) + (p.yhat ?? 0);
    d.normal = (d.normal ?? 0) + (p.normal ?? 0);
    d.peakHours += p.is_peak ? 1 : 0;
  }
  return [...days.values()]
    .sort((a, b) => (a.ts < b.ts ? -1 : 1))
    .map((d) => ({ ...d, observed: !d.gap && d.obsHours === 24 ? d.obsSum : null, peak: d.peakHours > 0 }));
}

function ChartTooltip({ active, payload, events, daily, alertDots, comparison, forecastLabel, scenarioLabel }) {
  if (!active || !payload?.length) return null;
  const r = payload[0].payload;
  const evs = daily ? [] : events.filter((e) => overlaps(hourOf(e.start), hourOf(e.end), r.ts, r.ts)).slice(0, 3);
  const gap = pctChange(r.yhat, r.normal);
  return (
    <Paper withBorder shadow="sm" p="xs" radius="sm" maw={290}>
      <Stack gap={2}>
        <Text size="xs" fw={600}>
          {daily ? fmtDateTime(r.ts).slice(0, 10) : fmtDateTime(r.ts)}
        </Text>
        {alertDots && !daily
          ? r.alerts > 0 && (
              <Text size="xs" fw={700} c="satim.7">
                {fr.ui.chart.alertsTip(r.alerts)}
              </Text>
            )
          : r.peak && (
              <Text size="xs" fw={700} c="satim.7">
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
            <Text size="xs" c="satim.7">
              {forecastLabel} : <b>{tx(r.yhat)}</b>
              {comparison ? ` ${fr.forecast.txPerHour}` : ` (${signedPct(gap)} ${fr.ui.chart.vsNormal})`}
            </Text>
            {!daily && r.lo != null && (
              <Text size="xs" c="dimmed">
                {fr.forecast.band} : {tx(r.lo)} – {tx(r.hi)}
              </Text>
            )}
            {!comparison && (
              <Text size="xs" c="dimmed">
                {fr.forecast.normal} : {tx(r.normal)}
              </Text>
            )}
          </>
        )}
        {r.scenario != null && (
          <Text size="xs" c="orange.8">
            {scenarioLabel} : <b>{tx(r.scenario)}</b>{comparison && ` ${fr.forecast.txPerHour}`}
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

export default function ForecastChart({
  history, forecast, events = [], hours = 168, daily = false, height = 360, comparison = false,
  comparisonLabel, comparisonPeriod, focusAt, alertDots = false,
}) {
  const theme = useMantineTheme();
  // Axis, grid and observed-line colors follow the color scheme (the wall screen is dark).
  const dark = useComputedColorScheme("light") === "dark";
  const ink = dark ? brand.wallText : brand.ink;
  const axis = dark ? brand.wallMuted : brand.muted;
  const grid = dark ? brand.wallLine : brand.line;
  const points = useMemo(() => (forecast?.points ?? []).filter((p) => p.lead <= hours), [forecast, hours]);
  const rows = useMemo(() => (daily ? dailyRows(history, points) : hourlyRows(history, points)), [daily, history, points]);
  const hasScenario = !daily && rows.some((r) => r.scenario != null);
  const forecastLabel = comparison ? fr.validation.preview.current : fr.forecast.forecast;
  const scenarioLabel = comparison ? (comparisonLabel ?? fr.validation.preview.approved) : fr.forecast.scenario;
  const scenarioLine = hasScenario && (
    <Line dataKey="scenario" name={scenarioLabel} stroke={theme.colors.orange[6]} strokeDasharray="6 3"
          dot={false} strokeWidth={comparison ? 2.5 : 1.5} isAnimationActive={false} />
  );

  if (!rows.length) {
    return (
      <Text size="sm" c="dimmed" ta="center" py="xl">
        {fr.ui.chart.noData}
      </Text>
    );
  }
  const first = rows[0].ts;
  const last = rows[rows.length - 1].ts;
  const shifted = comparisonPeriod && visiblePeriod(...comparisonPeriod, first, last);
  const firstForecast = rows.find((r) => r.yhat != null)?.ts;
  const asOf = forecast?.as_of ? (daily ? null : hourOf(forecast.as_of)) : null;
  const shortRange = !daily && hours <= 24;
  const ticks = daily
    ? rows.map((r) => r.ts)
    : rows.filter((r) => (shortRange ? Number(r.ts.slice(11, 13)) % 6 === 0 : r.ts.slice(11, 13) === "00")).map((r) => r.ts);
  const tickFmt = daily || !shortRange ? ddmm : (ts) => (ts.slice(11, 13) === "00" ? ddmm(ts) : hhmm(ts));

  // The highest flagged peak gets a label, so the next big peak is visible without hovering.
  const showAlerts = alertDots && !daily;
  const top = showAlerts ? null : rows.filter((r) => r.peak && r.yhat != null).sort((a, b) => b.yhat - a.yhat)[0];
  const alertDot = ({ cx, cy, payload, index }) =>
    payload.alertY == null || cx == null || cy == null ? (
      <g key={index} />
    ) : (
      <circle key={index} cx={cx} cy={cy} r={4} fill={brand.peak} stroke="white" strokeWidth={1.5} />
    );

  const statusColor = (s) => theme.colors[colors.eventStatus[s] ?? "gray"][4];
  const peakDot = ({ cx, cy, payload, index }) =>
    !payload.peak || cx == null || cy == null ? (
      <g key={index} />
    ) : (
      <circle key={index} cx={cx} cy={cy} r={4} fill={brand.peak} stroke="white" strokeWidth={1.5} />
    );

  return (
    <ResponsiveContainer width="100%" height={height}>
      <ComposedChart data={rows} margin={{ top: comparison ? 8 : 26, right: 16, bottom: 0, left: 4 }}
                     accessibilityLayer={comparison}>
        <CartesianGrid stroke={grid} vertical={false} />
        <XAxis dataKey="ts" ticks={ticks} tickFormatter={tickFmt} interval="preserveStartEnd" minTickGap={16}
               fontSize={11} stroke={axis} />
        <YAxis tickFormatter={(v) => tx(v)} width={64} fontSize={11} stroke={axis} />
        <Tooltip content={<ChartTooltip events={events} daily={daily} comparison={comparison}
                                       forecastLabel={forecastLabel} scenarioLabel={scenarioLabel}
                                       alertDots={!comparison && alertDots} />} />
        <Legend verticalAlign="bottom" height={28} iconSize={10} wrapperStyle={{ fontSize: 12 }}
                formatter={(text) => <span style={{ color: ink }}>{text}</span>} />

        {!comparison && firstForecast && (
          <ReferenceArea x1={firstForecast} x2={last} fill={brand.forecastZone} stroke="none" ifOverflow="hidden"
                         label={{ value: fr.ui.forecastZone, position: "insideTopRight", fontSize: 11, fill: brand.forecast }} />
        )}
        {!comparison && firstForecast && first < firstForecast && (
          <ReferenceArea x1={first} x2={firstForecast} fill="transparent" stroke="none" ifOverflow="hidden"
                         label={{ value: fr.ui.history, position: "insideTopLeft", fontSize: 11, fill: axis }} />
        )}

        {comparison && ["before", "after"].map((phase) => {
          const period = forecast?.phases?.[phase];
          if (!period) return null;
          const [x1, x2] = period;
          const color = theme.colors.orange[5];
          return x1 === x2
            ? <ReferenceLine key={phase} x={x1} stroke={color} strokeDasharray="3 3" />
            : <ReferenceArea key={phase} x1={x1} x2={x2} fill={color} fillOpacity={0.08} stroke="none" />;
        })}

        {!daily &&
          events.map((e) => {
            const period = visiblePeriod(e.start, e.end, first, last);
            if (!period) return null;
            const [x1, x2] = period;
            if (comparison && x1 === x2) {
              return <ReferenceLine key={e.event_id} x={x1} stroke={statusColor(e.status)} strokeDasharray="3 3" />;
            }
            return (
              <ReferenceArea key={e.event_id} x1={x1} x2={x2} fill={statusColor(e.status)} fillOpacity={comparison ? 0.16 : 0.07}
                             stroke="none" ifOverflow="hidden" />
            );
          })}

        {!daily && shifted && (
          shifted[0] === shifted[1]
            ? <ReferenceLine x={shifted[0]} stroke={theme.colors.orange[6]} strokeDasharray="4 3" />
            : <ReferenceArea x1={shifted[0]} x2={shifted[1]} fill={theme.colors.orange[5]} fillOpacity={0.1}
                             stroke={theme.colors.orange[5]} strokeDasharray="4 3" ifOverflow="hidden" />
        )}

        {asOf && asOf >= first && asOf <= last && (
          <ReferenceLine x={asOf} stroke={ink} strokeDasharray="4 3"
                         label={{ value: fr.ui.now, position: "top", fontSize: 11, fill: ink }} />
        )}
        {!daily && focusAt && rows.some((row) => row.ts === focusAt) && (
          <ReferenceLine x={focusAt} stroke={theme.colors.orange[6]} strokeWidth={2} strokeDasharray="4 3" />
        )}

        {!comparison && !daily && (
          <Area dataKey="band" name={fr.forecast.band} fill={brand.band} stroke="none" isAnimationActive={false}
                connectNulls={false} legendType="square" />
        )}
        {!comparison && (
          <>
            <Line dataKey="normal" name={fr.forecast.normal} stroke={theme.colors.gray[5]} strokeDasharray="5 4" dot={false}
                  strokeWidth={1} isAnimationActive={false} />
            <Line dataKey="observed" name={fr.forecast.observed} stroke={ink} dot={daily ? { r: 2 } : false}
                  strokeWidth={1.6} connectNulls={false} isAnimationActive={false} />
            {scenarioLine}
          </>
        )}
        <Line dataKey="yhat" name={forecastLabel} stroke={brand.forecast} dot={comparison || showAlerts ? false : peakDot}
              activeDot={{ r: 4 }} strokeWidth={2} isAnimationActive={false} />
        {!comparison && showAlerts && (
          <Line dataKey="alertY" name={fr.ui.chart.alertsLegend} stroke={brand.peak} strokeOpacity={0} legendType="circle"
                dot={alertDot} activeDot={false} connectNulls={false} isAnimationActive={false} />
        )}
        {comparison && scenarioLine}

        {top && (
          <ReferenceDot x={top.ts} y={top.yhat} r={6} fill={brand.peak} stroke="white" strokeWidth={2}
                        label={{ value: `${fr.ui.chart.peakShort} ${signedPct(pctChange(top.yhat, top.normal))}`, position: "top",
                                 fontSize: 11, fontWeight: 700, fill: brand.peak }} />
        )}
      </ComposedChart>
    </ResponsiveContainer>
  );
}
