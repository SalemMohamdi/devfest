import { useState } from "react";
import { Accordion, Alert, Badge, Button, Group, ScrollArea, Select, SimpleGrid, Stack, Table, Tabs, Text } from "@mantine/core";
import { fmtDateTime, fmtPeriod, fr, num } from "../i18n/fr.js";
import { signedPct } from "../utils/ops.js";

const t = fr.assistant;
const volume = (value) => value == null ? fr.common.none : `${num(value)} tx/h`;
const signedVolume = (value) => `${value > 0 ? "+" : ""}${volume(value)}`;

function Drivers({ hour }) {
  const [showAll, setShowAll] = useState(false);
  const { attribution, event_effects: effects } = hour;
  const drivers = showAll ? attribution.drivers : attribution.top_drivers;
  return (
    <Stack gap="sm">
      {attribution.status === "conflict" && <Alert color="orange">{attribution.note}</Alert>}
      {drivers.length > 0 && (
        <Table.ScrollContainer minWidth={420}>
          <Table verticalSpacing="xs">
            <Table.Thead><Table.Tr>
              <Table.Th>{t.factor}</Table.Th>
              <Table.Th ta="right">{fr.forecast.txPerHour}</Table.Th>
              <Table.Th ta="right">{t.share}</Table.Th>
            </Table.Tr></Table.Thead>
            <Table.Tbody>
              {drivers.map((driver) => (
                <Table.Tr key={driver.label}>
                  <Table.Td>{driver.label}</Table.Td>
                  <Table.Td className="tf-num" ta="right">{signedVolume(driver.tx_per_hour)}</Table.Td>
                  <Table.Td className="tf-num" ta="right">{signedPct(driver.share_of_forecast_pct, 1)}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
      {attribution.drivers.length > attribution.top_drivers.length && (
        <Button size="compact-xs" variant="subtle" w="fit-content" onClick={() => setShowAll((current) => !current)}>
          {showAll ? t.fewerFactors : t.moreFactors}
        </Button>
      )}
      {attribution.status !== "conflict" && <Text size="xs" c="dimmed">{attribution.note}</Text>}
      {attribution.breakdown && (
        <div>
          <Text size="sm" fw={650} mb="xs">{t.breakdown}</Text>
          <SimpleGrid type="container" cols={{ base: 2, "560px": 4 }} spacing="xs" className="tf-assistant-breakdown">
            {Object.entries(attribution.breakdown).map(([name, value]) => (
              <div key={name}>
                <Text size="xs" c="dimmed">{t[name]}</Text>
                <Text size="sm" fw={650}>{name === "reference" ? volume(value) : signedVolume(value)}</Text>
              </div>
            ))}
          </SimpleGrid>
        </div>
      )}
      {hour.seasonal_baseline != null && (
        <Text size="sm" c="dimmed">{t.baseline} · {volume(hour.seasonal_baseline)}</Text>
      )}
      {effects.length > 0 && (
        <Stack gap={6}>
          <Text size="sm" fw={650}>{t.estimatedEventEffect}</Text>
          {effects.map((effect) => (
            <div key={`${effect.event_id}-${effect.bank_id}`}>
              <Text size="sm" fw={600}>{effect.title} · {effect.bank_id}</Text>
              <Text size="xs" c="dimmed">{fmtPeriod(effect.start, effect.end)} · {signedPct(effect.effect_pct, 1)}</Text>
              {effect.hour_share_pct != null && (
                <Text size="xs">{t.eventShare} · {signedPct(effect.hour_share_pct, 1)}</Text>
              )}
            </div>
          ))}
        </Stack>
      )}
    </Stack>
  );
}

function Uncertainty({ hour }) {
  const evaluation = hour.evaluation;
  return (
    <Stack gap="xs">
      {hour.range && (
        <>
          <Text size="sm" fw={650}>{fr.forecast.band} · {num(hour.range.lo)}–{volume(hour.range.hi)}</Text>
          <Text size="sm" c="dimmed">{t.bandHelp}</Text>
        </>
      )}
      <Group>
        <Badge color={hour.confidence === "limited" ? "orange" : "gray"} variant="light">
          {hour.confidence === "limited" ? t.limited : t.historical}
        </Badge>
      </Group>
      {evaluation && (
        <Text size="sm">
          WAPE {num(evaluation.wape_pct)} % · {num(evaluation.observations)} points · {evaluation.scope}
          {evaluation.coverage_pct != null && ` · Couverture historique ${num(evaluation.coverage_pct)} %`}
        </Text>
      )}
      {hour.uncertainty_sources.length > 0 && (
        <Text component="ul" size="sm" pl="lg" my={0}>
          {hour.uncertainty_sources.map((source) => <li key={source}>{source}</li>)}
        </Text>
      )}
    </Stack>
  );
}

export function ForecastExplanation({ reply }) {
  const [at, setAt] = useState(reply.hours[0].ts);
  const hour = reply.hours.find((point) => point.ts === at);
  const hourPicker = reply.hours.length > 1 && (
    <Select aria-label={t.lead} size="xs" w="fit-content" allowDeselect={false} value={at} onChange={setAt}
            data={reply.hours.map((p) => ({ value: p.ts, label: `+${p.lead_hours} h · ${fmtDateTime(p.ts)}` }))} />
  );
  return (
    <Tabs defaultValue="summary">
      <Tabs.List>
        <Tabs.Tab value="summary">{t.summary}</Tabs.Tab>
        <Tabs.Tab value="drivers">{t.drivers}</Tabs.Tab>
        <Tabs.Tab value="uncertainty">{t.uncertainty}</Tabs.Tab>
      </Tabs.List>
      <Tabs.Panel value="summary" pt="sm">
        <Text size="sm" className="tf-assistant-answer">{reply.answer}</Text>
      </Tabs.Panel>
      <Tabs.Panel value="drivers" pt="sm">
        <Stack gap="sm">{hourPicker}<Drivers hour={hour} /></Stack>
      </Tabs.Panel>
      <Tabs.Panel value="uncertainty" pt="sm">
        <Stack gap="sm">{hourPicker}<Uncertainty hour={hour} /></Stack>
      </Tabs.Panel>
    </Tabs>
  );
}

export function WatchHours({ hours }) {
  return (
    <Accordion variant="contained">
      <Accordion.Item value="hours">
        <Accordion.Control>{t.watchlist}</Accordion.Control>
        <Accordion.Panel>
          <ScrollArea.Autosize mah={280}>
            <Table.ScrollContainer minWidth={450}>
              <Table verticalSpacing="xs">
                <Table.Thead><Table.Tr>
                  <Table.Th>{t.lead}</Table.Th>
                  <Table.Th ta="right">{fr.forecast.forecast}</Table.Th>
                  <Table.Th ta="right">{t.upperBound}</Table.Th>
                  <Table.Th ta="right">{t.threshold}</Table.Th>
                </Table.Tr></Table.Thead>
                <Table.Tbody>
                  {hours.map((point) => (
                    <Table.Tr key={point.ts}>
                      <Table.Td>{fmtDateTime(point.ts)}</Table.Td>
                      <Table.Td ta="right">{volume(point.yhat)}</Table.Td>
                      <Table.Td ta="right">{volume(point.hi)}</Table.Td>
                      <Table.Td ta="right">{volume(point.threshold)}</Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            </Table.ScrollContainer>
          </ScrollArea.Autosize>
        </Accordion.Panel>
      </Accordion.Item>
    </Accordion>
  );
}
