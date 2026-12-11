// HorizonCards — the 3 cards "+1 h / +24 h / +7 jours" from GET /forecasts/summary.
// Each card: forecast with its 80 % range, the usual level and the % gap, the next expected peak.
// Always a range: a forecast is an estimate, not a certainty (CLAUDE.md §7.2).
import { Badge, Card, Group, SimpleGrid, Skeleton, Stack, Text } from "@mantine/core";
import { fmtDateTime, fr, num } from "../i18n/fr.js";

/** Volumes are shown as whole transactions per hour: 4060.4 -> "4 060". */
const tx = (v) => (v == null ? fr.common.none : num(Math.round(v)));

function pctText(pct) {
  if (pct == null) return fr.common.none;
  const rounded = Math.round(pct * 10) / 10;
  return `${rounded > 0 ? "+" : ""}${new Intl.NumberFormat("fr-FR").format(rounded)} %`;
}

function pctColor(pct) {
  if (pct == null) return "gray";
  if (pct >= 30) return "red";
  if (pct >= 10) return "orange";
  if (pct <= -10) return "blue";
  return "gray";
}

function HorizonCard({ card }) {
  return (
    <Card withBorder radius="md" padding="md">
      <Stack gap={6}>
        <Group justify="space-between" wrap="nowrap">
          <Text size="sm" c="dimmed" fw={500}>
            {fr.horizonsLong[card.horizon]}
          </Text>
          <Badge variant="light" color="gray">
            {fr.horizons[card.horizon]}
          </Badge>
        </Group>

        <Group gap={6} align="baseline">
          <Text fz={28} fw={700} lh={1}>
            {tx(card.yhat)}
          </Text>
          <Text size="sm" c="dimmed">
            {fr.forecast.txPerHour}
          </Text>
        </Group>
        <Text size="xs" c="dimmed">
          {fr.forecast.band} : {tx(card.lo)} – {tx(card.hi)}
        </Text>

        <Group gap={6}>
          <Badge color={pctColor(card.pct_vs_normal)} variant="light">
            {pctText(card.pct_vs_normal)}
          </Badge>
          <Text size="xs" c="dimmed">
            {fr.alert.vsNormal} ({tx(card.normal)})
          </Text>
        </Group>

        <Text size="sm">
          {card.next_peak ? (
            <>
              <Text span c="red.7" fw={600}>
                {fr.forecast.nextPeak}
              </Text>{" "}
              : {fmtDateTime(card.next_peak.ts)} · {tx(card.next_peak.yhat)} {fr.forecast.txPerHour}
            </>
          ) : (
            <Text span c="dimmed">
              {fr.forecast.noPeak}
            </Text>
          )}
        </Text>
      </Stack>
    </Card>
  );
}

export default function HorizonCards({ summary, loading }) {
  if (loading || !summary) {
    return (
      <SimpleGrid cols={{ base: 1, sm: 3 }}>
        {[0, 1, 2].map((i) => (
          <Skeleton key={i} h={170} radius="md" />
        ))}
      </SimpleGrid>
    );
  }
  return (
    <SimpleGrid cols={{ base: 1, sm: 3 }}>
      {summary.cards.map((card) => (
        <HorizonCard key={card.horizon} card={card} />
      ))}
    </SimpleGrid>
  );
}
