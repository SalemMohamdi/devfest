import { useEffect, useRef, useState } from "react";
import { Alert, Badge, Center, Group, Loader, SimpleGrid, Stack, Text } from "@mantine/core";
import { api } from "../api/client.js";
import { fmtPeriod, fr, label } from "../i18n/fr.js";
import { pctChange, signedPct, sumOf, tx } from "../utils/ops.js";
import ForecastChart from "./ForecastChart.jsx";

const copy = fr.validation.preview;

export function ApprovalComparison({ event, preview, comparisonLabel }) {
  const phases = Object.entries(preview.phases ?? (preview.window ? { during: preview.window } : {}));
  if (!preview.window && !phases.length) return <Alert color="gray">{copy.outsideHorizon}</Alert>;
  if (!preview.points.length) return <Alert color="gray">{copy.noData}</Alert>;

  const unchanged = preview.points.every((p) => p.yhat === p.scenario_yhat);

  return (
    <Stack gap="sm">
      <div>
        <Text size="sm" fw={600}>{copy.volume}</Text>
        <Text size="xs" c="dimmed">
          {preview.channels.map((channel) => label("channelsShort", channel)).join(", ")}
        </Text>
      </div>
      <SimpleGrid type="container" cols={{ base: 1, "560px": phases.length }} spacing="sm">
        {phases.map(([phase, [first, last]]) => {
          const points = preview.points.filter((p) => first <= p.ts && p.ts <= last);
          const current = sumOf(points, "yhat");
          const approved = sumOf(points, "scenario_yhat");
          const change = pctChange(approved, current);
          return (
            <Stack key={phase} gap={2}>
              <Text size="sm" fw={600}>{copy.phases[phase]}</Text>
              <Text size="xs" c="dimmed">{fmtPeriod(first, last)}</Text>
              <Group gap="xs">
                <Text fw={700} aria-label={`${copy.current} ${tx(current)}, ${comparisonLabel ?? copy.approved} ${tx(approved)}`}>
                  {tx(current)} → {tx(approved)}
                </Text>
                {change != null && <Badge color="orange" variant="light">{signedPct(change, 1)}</Badge>}
              </Group>
            </Stack>
          );
        })}
      </SimpleGrid>
      {(preview.fallback || unchanged) && (
        <Text size="sm" c="dimmed">{preview.fallback ? copy.fallback : copy.unchanged}</Text>
      )}
      <Text size="xs" c="dimmed">{copy.estimate}</Text>
      <ForecastChart forecast={preview} events={[event]} comparison comparisonLabel={comparisonLabel} height={300} />
    </Stack>
  );
}

export default function ApprovalPreview({ event, onQueueChanged }) {
  const [preview, setPreview] = useState(null);
  const [error, setError] = useState(null);
  const request = useRef(null);

  useEffect(() => {
    let active = true;
    request.current ??= api.getApprovalPreview(event.event_id);
    request.current.then((data) => {
      if (active) setPreview(data);
    }).catch((err) => {
      if (!active) return;
      if (err.status === 409 || err.status === 404) {
        setError(copy.stale);
        onQueueChanged();
      } else {
        setError(err.message);
      }
    });
    return () => { active = false; };
  }, [event.event_id, onQueueChanged]);

  return (
    <Stack gap="md">
      <div>
        <Text fw={600}>{event.title}</Text>
        <Text size="sm" c="dimmed">
          {event.bank_id} · {fmtPeriod(event.start, event.end)} · {fr.eventForm.fields.impact} {label("impact", event.impact).toLowerCase()}
        </Text>
      </div>
      {!preview && !error && (
        <Center py="xl">
          <Group gap="xs" role="status"><Loader size="sm" /><Text size="sm">{fr.forecast.running}</Text></Group>
        </Center>
      )}
      {error && <Alert color="red">{error}</Alert>}
      {preview && <ApprovalComparison event={event} preview={preview} />}
    </Stack>
  );
}
