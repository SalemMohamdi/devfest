// EventEffects (FE-7): "Effet estimé" of each event on the forecast shown, from GET /forecasts → explanations.
// The server computes them (forecast with vs without the event, ml.predict.explain) and stores them with the run,
// so these numbers always belong to the forecast on screen. Every line carries the "estimation" wording
// (CLAUDE.md §7.2): an effect is never presented as a certainty or a cause.
// Pending / proposed events only come back when the dashboard asks for the scenario (scenario=true).
import { Badge, Card, Group, Stack, Text } from "@mantine/core";
import { colors, fmtPeriod, fr, label } from "../i18n/fr.js";

const round = (x) => (x == null ? null : Math.round(x));
const signed = (x) => `${x > 0 ? "+" : ""}${x} %`;

/** "Effet estimé : +51 % (fourchette +43 % à +76 %)", or without the range when the model gives none. */
function effectText(x) {
  const pct = round(x.effect_pct);
  const lo = round(x.effect_lo_pct);
  const hi = round(x.effect_hi_pct);
  if (lo == null || hi == null) return fr.forecast.effect(pct, pct, pct).split(" (")[0];
  return fr.forecast.effect(pct, lo, hi);
}

export default function EventEffects({ explanations = [], showBank = false }) {
  if (!explanations.length) return null;
  return (
    <Card withBorder radius="md" padding="md">
      <Text fw={600} mb="xs">
        {fr.forecast.effectsTitle}
      </Text>
      <Stack gap="xs">
        {explanations.map((x) => {
          const scenarioOnly = x.status === "en_attente" || x.status === "propose";
          return (
            <Group key={`${x.bank_id}-${x.event_id}`} justify="space-between" wrap="nowrap" align="flex-start">
              <div style={{ minWidth: 0, flex: 1 }}>
                <Group gap="xs" wrap="nowrap">
                  <Badge size="sm" variant="light" color={colors.eventStatus[x.status] ?? "gray"} miw={100}>
                    {label("eventStatus", x.status)}
                  </Badge>
                  {showBank && x.bank_id && (
                    <Badge size="sm" variant="outline" color="gray">
                      {x.bank_id}
                    </Badge>
                  )}
                  <Text size="sm" lineClamp={1}>
                    {x.title}
                  </Text>
                </Group>
                <Text size="xs" c="dimmed" mt={2}>
                  {x.event_id} · {fmtPeriod(x.start, x.end)}
                  {scenarioOnly && ` · ${fr.forecast.scenario}`}
                </Text>
              </div>
              <div style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                <Text size="sm" fw={600} c={x.effect_pct >= 0 ? "teal.8" : "red.8"}>
                  {signed(round(x.effect_pct))}
                </Text>
                <Text size="xs" c="dimmed">
                  {effectText(x)}
                </Text>
              </div>
            </Group>
          );
        })}
      </Stack>
      <Text size="xs" c="dimmed" mt="sm">
        {fr.forecast.estimateNote}
      </Text>
    </Card>
  );
}
