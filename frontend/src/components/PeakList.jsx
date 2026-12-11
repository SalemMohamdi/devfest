// PeakList — the next predicted peak periods ("Prochains pics"), easy to scan.
// Source: the alerts of the latest forecast run (same peak rule as the chart's red dots), so every row is real.
import { Badge, Group, Stack, Text } from "@mantine/core";
import EmptyState from "./EmptyState.jsx";
import { colors, fmtPeriod, fr, label } from "../i18n/fr.js";
import { linkedIds, peakVolume, signedPct, tx } from "../utils/ops.js";

export default function PeakList({ peaks, eventsById = {}, showBank = false, max = 5 }) {
  if (!peaks.length) {
    return (
      <EmptyState icon="check" tone="ok" text={fr.ui.peaks.empty} />
    );
  }
  return (
    <Stack gap={0}>
      {peaks.slice(0, max).map((a) => {
        const vol = peakVolume(a);
        const ev = linkedIds(a).map((id) => eventsById[id]?.title ?? id);
        return (
          <Group key={a.alert_id} gap="sm" wrap="nowrap" align="flex-start" py={8} className="tf-row"
                 style={{ borderBottom: "1px solid var(--mantine-color-gray-2)" }}>
            <div style={{ width: 4, alignSelf: "stretch", borderRadius: 2,
                          background: `var(--mantine-color-${colors.priority[a.priority]}-6)` }} />
            <Stack gap={2} style={{ flex: 1, minWidth: 0 }}>
              <Group justify="space-between" wrap="nowrap" gap="xs">
                <Text size="sm" fw={600} className="tf-num">
                  {fmtPeriod(a.start, a.end)}
                </Text>
                <Text size="sm" fw={700} c="satim.7" className="tf-num" style={{ whiteSpace: "nowrap" }}>
                  {signedPct(a.pct_vs_normal)}
                </Text>
              </Group>
              <Group gap={6} wrap="wrap">
                <Text size="xs" c="dimmed">
                  {showBank ? `${a.bank_id} · ` : ""}
                  {a.channel ? label("channelsShort", a.channel) : fr.alert.bankTotal}
                  {vol != null && ` · ${fr.ui.peaks.max} ${tx(vol)} ${fr.forecast.txPerHour}`}
                </Text>
                <Badge size="xs" variant="light" color={colors.priority[a.priority]}>
                  {fr.alert.priority[a.priority]}
                </Badge>
                {a.status === "prise_en_compte" && (
                  <Badge size="xs" variant="dot" color="green">
                    {fr.ui.peaks.acked}
                  </Badge>
                )}
              </Group>
              {ev.length > 0 && (
                <Text size="xs" lineClamp={1}>
                  {fr.ui.peaks.event} : {ev.join(", ")}
                </Text>
              )}
            </Stack>
          </Group>
        );
      })}
    </Stack>
  );
}
