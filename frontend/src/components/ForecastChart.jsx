// ForecastChart — one series (bank × channel): observed history, then the forecast with its 80 % band.
//   - grey line   : observed volume (null = feed gap -> the line breaks, it is never drawn as 0)
//   - blue line   : forecast, inside its 80 % uncertainty band (always shown: estimate, not certainty)
//   - dashed line : usual level for that hour of the week
//   - red dots    : hours flagged "Pic de volume attendu"
//   - shaded areas: events in the window, coloured by status (confirmé, estimé, en attente…)
// Timestamps stay "…+01:00" strings: the x axis is a category axis, never the browser's local time.
import { useMemo } from "react";
import { Paper, Stack, Text, useMantineTheme } from "@mantine/core";
import {
  Area, CartesianGrid, ComposedChart, Legend, Line, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip,
  XAxis, YAxis,
} from "recharts";
import { colors, fmtDateTime, fr, num } from "../i18n/fr.js";

/** Volumes are shown as whole transactions per hour: 4060.4 -> "4 060". */
const tx = (v) => (v == null ? fr.common.none : num(Math.round(v)));

const hourOf = (iso) => `${iso.slice(0, 13)}:00:00+01:00`; // floor to the hour, string only
const ddmm = (iso) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;

/** Merge history + forecast points into one row per hour. */
function buildRows(history, forecast) {
  const rows = new Map();
  const row = (ts) => {
    if (!rows.has(ts)) rows.set(ts, { ts });
    return rows.get(ts);
  };
  for (const p of history?.points ?? []) row(p.ts).observed = p.value;
  for (const p of forecast?.points ?? []) {
    const r = row(p.ts);
    r.yhat = p.yhat;
    r.band = p.lo != null && p.hi != null ? [p.lo, p.hi] : null;
    r.lo = p.lo;
    r.hi = p.hi;
    r.normal = p.normal;
    r.peak = p.is_peak;
    r.scenario = p.scenario_yhat ?? null; // "si approuvé" curve (FE-7): only when the API was asked scenario=true
    if (p.observed != null) r.observed = p.observed; // replay mode
  }
  return [...rows.values()].sort((a, b) => (a.ts < b.ts ? -1 : 1));
}

/** Event -> [x1, x2] snapped to rows of the chart, or null if outside the window. */
function eventSpan(event, first, last) {
  const x1 = hourOf(event.start) < first ? first : hourOf(event.start);
  const x2 = hourOf(event.end) > last ? last : hourOf(event.end);
  return x1 <= x2 && x1 <= last && x2 >= first ? [x1, x2] : null;
}

function ChartTooltip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const r = payload[0].payload;
  return (
    <Paper withBorder shadow="sm" p="xs" radius="sm">
      <Stack gap={2}>
        <Text size="xs" fw={600}>
          {fmtDateTime(r.ts)}
        </Text>
        {r.observed !== undefined && (
          <Text size="xs">
            {fr.forecast.observed} : {tx(r.observed)}
          </Text>
        )}
        {r.yhat != null && (
          <>
            <Text size="xs" c="blue.7">
              {fr.forecast.forecast} : {tx(r.yhat)}
            </Text>
            <Text size="xs" c="dimmed">
              {fr.forecast.band} : {tx(r.lo)} – {tx(r.hi)}
            </Text>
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
        {r.peak && (
          <Text size="xs" c="red.7" fw={600}>
            {fr.forecast.peak}
          </Text>
        )}
      </Stack>
    </Paper>
  );
}

export default function ForecastChart({ history, forecast, events = [], height = 380 }) {
  const theme = useMantineTheme();
  const rows = useMemo(() => buildRows(history, forecast), [history, forecast]);
  const hasScenario = rows.some((r) => r.scenario != null);

  if (!rows.length) return null;
  const first = rows[0].ts;
  const last = rows[rows.length - 1].ts;
  const ticks = rows.filter((r) => r.ts.slice(11, 13) === "00").map((r) => r.ts);
  const asOf = forecast?.as_of ? hourOf(forecast.as_of) : null;

  const statusColor = (s) => theme.colors[colors.eventStatus[s] ?? "gray"][4];

  const peakDot = (props) => {
    const { cx, cy, payload, index } = props;
    if (!payload.peak || cx == null || cy == null) return <g key={index} />;
    return <circle key={index} cx={cx} cy={cy} r={4} fill={theme.colors.red[6]} stroke="white" strokeWidth={1} />;
  };

  return (
    <ResponsiveContainer width="100%" height={height}>
      <ComposedChart data={rows} margin={{ top: 10, right: 16, bottom: 0, left: 8 }}>
        <CartesianGrid strokeDasharray="3 3" vertical={false} />
        <XAxis dataKey="ts" ticks={ticks} tickFormatter={ddmm} interval="preserveStartEnd" minTickGap={24} fontSize={12} />
        <YAxis tickFormatter={(v) => tx(v)} width={70} fontSize={12} />
        <Tooltip content={<ChartTooltip />} />
        <Legend verticalAlign="top" height={30} iconSize={10} wrapperStyle={{ fontSize: 12 }} />

        {events.map((e) => {
          const span = eventSpan(e, first, last);
          return span ? (
            <ReferenceArea
              key={e.event_id}
              x1={span[0]}
              x2={span[1]}
              fill={statusColor(e.status)}
              fillOpacity={0.18}
              stroke={statusColor(e.status)}
              strokeOpacity={0.4}
              ifOverflow="hidden"
            />
          ) : null;
        })}

        {asOf && asOf >= first && asOf <= last && (
          <ReferenceLine x={asOf} stroke={theme.colors.gray[6]} strokeDasharray="4 4" />
        )}

        <Area
          dataKey="band"
          name={fr.forecast.band}
          fill={theme.colors.blue[3]}
          fillOpacity={0.55}
          stroke="none"
          isAnimationActive={false}
          connectNulls={false}
        />
        <Line
          dataKey="normal"
          name={fr.forecast.normal}
          stroke={theme.colors.gray[5]}
          strokeDasharray="5 4"
          dot={false}
          strokeWidth={1}
          isAnimationActive={false}
        />
        <Line
          dataKey="observed"
          name={fr.forecast.observed}
          stroke={theme.colors.dark[5]}
          dot={false}
          strokeWidth={1.5}
          connectNulls={false}
          isAnimationActive={false}
        />
        {hasScenario && (
          <Line
            dataKey="scenario"
            name={fr.forecast.scenario}
            stroke={theme.colors.orange[6]}
            strokeDasharray="6 3"
            dot={false}
            strokeWidth={1.5}
            isAnimationActive={false}
          />
        )}
        <Line
          dataKey="yhat"
          name={fr.forecast.forecast}
          stroke={theme.colors.blue[7]}
          dot={peakDot}
          activeDot={{ r: 4 }}
          strokeWidth={1.5}
          isAnimationActive={false}
        />
      </ComposedChart>
    </ResponsiveContainer>
  );
}

