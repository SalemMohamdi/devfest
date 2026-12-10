// AlertCard — one "Pic de volume attendu" alert (owner: M4). Reused by M3 on the Dashboard (compact mode).
// Props:
//   alert   : alert object from GET /api/alerts (ARCHITECTURE.md §7.4)
//   onAck   : optional (alert) => void. Shows the "Prendre en compte" button when the alert is "nouvelle".
//   compact : optional boolean. Hides the action/footer for small panels.
import { Badge, Button, Card, Group, Stack, Text } from "@mantine/core";
import { colors, fmtDateTime, fmtPeriod, fr, label } from "../i18n/fr.js";

export default function AlertCard({ alert, onAck, compact = false }) {
  const a = alert;
  const where = a.channel ? label("channelsShort", a.channel) : fr.alert.bankTotal;
  const faded = a.status === "remplacee";

  return (
    <Card withBorder radius="md" padding="md" opacity={faded ? 0.6 : 1}
          style={{ borderLeft: `5px solid var(--mantine-color-${colors.priority[a.priority]}-6)` }}>
      <Stack gap={6}>
        <Group justify="space-between" wrap="nowrap" align="flex-start">
          <div>
            <Text fw={700}>{fr.alert.title}</Text>
            <Text size="sm" c="dimmed">
              {a.bank_id} · {where} · {fmtPeriod(a.start, a.end)}
            </Text>
          </div>
          <Group gap={6} wrap="nowrap">
            <Badge color={colors.priority[a.priority]} variant="filled">
              {fr.alert.priority[a.priority]}
            </Badge>
            <Badge variant="light" color="gray">
              {label("horizons", a.horizon)}
            </Badge>
            <Badge variant="dot" color={colors.alertStatus[a.status]}>
              {fr.alert.status[a.status]}
            </Badge>
          </Group>
        </Group>

        <Text size="sm">
          <b>{fr.alert.reason} :</b> {a.reason}
        </Text>

        {a.capacity_pct != null && (
          <Text size="sm" c="orange.8">
            {fr.alert.capacity(a.capacity_pct)}
          </Text>
        )}

        {a.linked_event_ids?.length > 0 && (
          <Group gap={4}>
            <Text size="xs" c="dimmed">{fr.alert.linkedEvents} :</Text>
            {a.linked_event_ids.map((id) => (
              <Badge key={id} size="xs" variant="outline">{id}</Badge>
            ))}
          </Group>
        )}

        {!compact && (
          <>
            <Text size="sm">
              <b>{fr.alert.suggestedAction} :</b> {a.suggested_action}
            </Text>

            {a.status === "prise_en_compte" && (
              <Text size="xs" c="green.8">
                {fr.alert.ackedBy} {a.ack_by} · {fmtDateTime(a.ack_at)} — « {a.ack_comment} »
              </Text>
            )}

            <Group justify="space-between" mt={4}>
              <Text size="xs" c="dimmed" fs="italic">
                {fr.alert.humanDecision} {fr.forecast.estimateNote}
              </Text>
              {onAck && a.status === "nouvelle" && (
                <Button size="xs" variant="light" onClick={() => onAck(a)}>
                  {fr.alert.ack}
                </Button>
              )}
            </Group>
          </>
        )}
      </Stack>
    </Card>
  );
}
