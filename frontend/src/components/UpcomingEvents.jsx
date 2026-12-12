// UpcomingEvents — compact list of the next events that may move volumes. Events overlapping a predicted
// peak are flagged. The estimated effect comes from the forecast's explanations (never computed here).
import { Badge, Group, Stack, Text } from "@mantine/core";
import EmptyState from "./EmptyState.jsx";
import { colors, fmtPeriod, fr, label } from "../i18n/fr.js";
import { linkedIds, overlaps, signedPct } from "../utils/ops.js";

const NOT_COUNTED = new Set(["en_attente", "propose"]);

export default function UpcomingEvents({ events, categories = [], explanations = [], peaks = [], showBank = false, max = 6 }) {
  if (!events.length) {
    return (
      <EmptyState icon="calendar" text={fr.ui.events.empty} action={{ to: "/declare", label: fr.ui.events.add }} />
    );
  }
  const catName = (code) => categories.find((c) => c.code === code)?.label_fr ?? fr.common.none;
  // One effect per event. In a multi-bank view an event can have one effect per bank: no single number then.
  const byEvent = {};
  for (const x of explanations) (byEvent[x.event_id] ??= []).push(x);
  const effects = Object.fromEntries(
    Object.entries(byEvent).filter(([, xs]) => xs.length === 1).map(([id, xs]) => [id, xs[0]]),
  );
  const inPeak = (e) =>
    peaks.some(
      (a) =>
        linkedIds(a).includes(e.event_id) ||
        (overlaps(e.start, e.end, a.start, a.end) && (!a.channel || !e.channels?.length || e.channels.includes(a.channel))),
    );

  return (
    <Stack gap={0}>
      {events.slice(0, max).map((e) => {
        const fx = effects[e.event_id];
        const peak = inPeak(e);
        return (
          <Group key={e.event_id} gap="sm" wrap="nowrap" align="flex-start" py={8} className="tf-row"
                 style={{ borderBottom: "1px solid var(--mantine-color-gray-2)" }}>
            <Stack gap={0} align="center" w={44} style={{ flexShrink: 0 }}>
              <Text fw={700} lh={1.1} className="tf-num">
                {e.start.slice(8, 10)}
              </Text>
              <Text size="xs" c="dimmed">
                {e.start.slice(5, 7)}/{e.start.slice(2, 4)}
              </Text>
            </Stack>
            <Stack gap={3} style={{ flex: 1, minWidth: 0 }}>
              <Group justify="space-between" wrap="nowrap" gap="xs">
                <Text size="sm" fw={600} lineClamp={1}>
                  {e.title}
                </Text>
                {fx && (
                  <Text size="sm" fw={700} c={fx.effect_pct >= 0 ? "satim.7" : "blue.7"} style={{ whiteSpace: "nowrap" }}
                        title={fr.forecast.estimateNote}>
                    {signedPct(fx.effect_pct)}
                  </Text>
                )}
              </Group>
              <Text size="xs" c="dimmed" lineClamp={1}>
                {catName(e.category)} · {fmtPeriod(e.start, e.end)}
                {showBank && e.bank_id ? ` · ${e.bank_id}` : ""}
              </Text>
              <Group gap={4}>
                <Badge size="xs" variant="light" color={colors.eventStatus[e.status] ?? "gray"}>
                  {label("eventStatus", e.status)}
                </Badge>
                {e.impact && (
                  <Badge size="xs" variant="outline" color={colors.impact[e.impact] ?? "gray"}>
                    {fr.eventForm.fields.impact} : {label("impact", e.impact)}
                  </Badge>
                )}
                {peak && (
                  <Badge size="xs" variant="filled" color="satim">
                    {fr.ui.events.overlapsPeak}
                  </Badge>
                )}
              </Group>
              {fx && (
                <Text size="xs" c="dimmed">
                  {fx.effect_lo_pct == null
                    ? fr.forecast.estimateNote
                    : `${fr.forecast.effect(...[fx.effect_pct, fx.effect_lo_pct, fx.effect_hi_pct].map(Math.round))}. ${fr.forecast.estimateNote}`}
                </Text>
              )}
              {NOT_COUNTED.has(e.status) && (
                <Text size="xs" c="dimmed" fs="italic">
                  {fr.ui.events.notCounted}
                </Text>
              )}
            </Stack>
          </Group>
        );
      })}
    </Stack>
  );
}
