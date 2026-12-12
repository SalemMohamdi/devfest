import { useState } from "react";
import { Alert, Badge, Button, Group, Select, SimpleGrid, Stack, Text, TextInput, Title } from "@mantine/core";
import { api, calendarWhatIfActions } from "../api/client.js";
import { fmtDateTime, fmtPeriod, fr, label } from "../i18n/fr.js";
import { pctChange, signedPct, sumOf, tx } from "../utils/ops.js";
import { fromDateInput } from "../utils/time.js";
import ForecastChart from "./ForecastChart.jsx";

const copy = fr.whatIf;
const impactOptions = Object.entries(fr.impact).map(([value, text]) => ({ value, label: text }));
const selectProps = { allowDeselect: false, comboboxProps: { withinPortal: false } };

export function CalendarComparison({ event, result, action, comparisonLabel }) {
  if (!result.points.length) return <Alert color="gray">{fr.validation.preview.noData}</Alert>;

  const affected = result.points.filter((p) => p.yhat !== p.scenario_yhat);
  const shiftedPeriod = action === "move" ? result.scenario_period : null;
  const peak = (key) => affected.reduce((highest, p) => p[key] > highest[key] ? p : highest, affected[0]);
  const beforePeak = peak("yhat");
  const afterPeak = peak("scenario_yhat");
  const current = sumOf(affected, "yhat");
  const scenario = sumOf(affected, "scenario_yhat");
  const change = pctChange(scenario, current);

  return (
    <Stack gap="sm">
      <Text size="xs" c="dimmed">
        {result.bank_id} · {result.channels.map((channel) => label("channelsShort", channel)).join(", ")}
      </Text>
      {shiftedPeriod && (
        <Text size="sm"><b>{copy.shiftedPeriod}</b> · {fmtPeriod(...shiftedPeriod)}</Text>
      )}
      {affected.length > 0 ? (
        <SimpleGrid type="container" cols={{ base: 1, "480px": 2 }} spacing="sm">
          <div>
            <Text size="xs" c="dimmed">{copy.volume}</Text>
            <Group gap="xs">
              <Text fw={700}>{tx(current)} → {tx(scenario)}</Text>
              {change != null && <Badge variant="light" color="orange">{signedPct(change, 1)}</Badge>}
            </Group>
          </div>
          <div>
            <Text size="xs" c="dimmed">{copy.peak}</Text>
            <Text fw={700}>{tx(beforePeak.yhat)} → {tx(afterPeak.scenario_yhat)} {fr.forecast.txPerHour}</Text>
            <Text size="xs" c="dimmed">
              {fmtDateTime(beforePeak.ts)}
              {beforePeak.ts !== afterPeak.ts && ` → ${fmtDateTime(afterPeak.ts)}`}
            </Text>
          </div>
        </SimpleGrid>
      ) : (
        <Text size="sm" c="dimmed">{result.fallback ? fr.validation.preview.fallback : copy.noChange}</Text>
      )}
      <ForecastChart forecast={result} events={[event]} comparison comparisonLabel={comparisonLabel ?? copy.curve[action]}
                     comparisonPeriod={shiftedPeriod} height={310} />
    </Stack>
  );
}

export default function CalendarWhatIf({ event, user, banks, preferredBank }) {
  const actions = calendarWhatIfActions(event, user);
  const pickBank = user.role === "central_admin" && event.source === "calendar";
  const [action, setAction] = useState(actions[0]);
  const [bankId, setBankId] = useState(event.bank_id ?? user.bank_id ?? preferredBank ?? banks[0]?.bank_id);
  const [localStart, setLocalStart] = useState(event.start.slice(0, 16));
  const [impact, setImpact] = useState(event.impact);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);

  function update(setter, value) {
    setter(value);
    setResult(null);
    setError(null);
  }

  async function compare(submitEvent) {
    submitEvent.preventDefault();
    setLoading(true);
    setError(null);
    setResult(null);
    try {
      const params = { action, bank_id: bankId };
      if (action === "move") {
        const [date, time] = localStart.split("T");
        params.start = fromDateInput(date, time);
      }
      if (action === "impact") params.impact = impact;
      setResult(await api.getCalendarWhatIf(event.event_id, params));
    } catch (err) {
      setError(err.status === 409 ? copy.unavailable : err.message);
    } finally {
      setLoading(false);
    }
  }

  const needsStart = action === "move";
  const needsImpact = action === "impact";
  const canSubmit = bankId
    && (!needsStart || (localStart && localStart !== event.start.slice(0, 16)))
    && (!needsImpact || (impact && impact !== event.impact));

  return (
    <Stack gap="md">
      <div>
        <Title order={4}>{event.title}</Title>
        <Text size="sm" c="dimmed">{fmtPeriod(event.start, event.end)}</Text>
      </div>
      <form onSubmit={compare}>
        <Stack gap="sm">
          <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm">
            <Select label={copy.choice} value={action} onChange={(value) => update(setAction, value)}
                    data={actions.map((value) => ({ value, label: copy.action[value] }))}
                    disabled={loading} {...selectProps} />
            {pickBank && (
              <Select label={fr.filters.bank} value={bankId} onChange={(value) => update(setBankId, value)}
                      data={banks.map((b) => ({ value: b.bank_id, label: b.name }))}
                      disabled={loading} {...selectProps} />
            )}
            {needsStart && (
              <TextInput type="datetime-local" label={copy.newStart} description={copy.keepDuration}
                         value={localStart} onChange={(e) => update(setLocalStart, e.currentTarget.value)}
                         disabled={loading} required />
            )}
            {needsImpact && (
              <Select label={copy.newImpact} value={impact} onChange={(value) => update(setImpact, value)}
                      data={impactOptions} disabled={loading} {...selectProps} />
            )}
          </SimpleGrid>
          <Group gap="sm">
            <Button type="submit" loading={loading} disabled={!canSubmit}>{copy.compare}</Button>
            <Text size="xs" c="dimmed" role="status">{loading ? fr.forecast.running : copy.readOnly}</Text>
          </Group>
        </Stack>
      </form>
      {error && <Alert color="red">{error}</Alert>}
      {result && <CalendarComparison event={event} result={result} action={action} />}
    </Stack>
  );
}
