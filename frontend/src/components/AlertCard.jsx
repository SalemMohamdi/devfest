// AlertCard — full expected peak alert, with related events and acknowledgment.
import { Badge, Button, Card, Group, Stack, Text } from "@mantine/core";
import { colors, fmtDateTime, fmtPeriod, fr, label } from "../i18n/fr.js";
import { alertReason } from "../utils/ops.js";
import LinkedEvents from "./LinkedEvents.jsx";

export default function AlertCard({ alert, eventsById, onAck, highlighted = false, compact = false }) {
  const a = alert;
  const where = a.channel ? label("channelsShort", a.channel) : fr.alert.bankTotal;
  const faded = a.status === "remplacee";

  return (
    <Card id={`alert-${a.alert_id}`} tabIndex={highlighted ? -1 : undefined}
          className={highlighted ? "tf-alert-highlighted" : undefined}
          withBorder radius="md" padding="md" opacity={faded && !highlighted ? 0.6 : 1}
          style={{ borderLeft: `5px solid var(--mantine-color-${colors.priority[a.priority]}-6)` }}>
      <Stack gap={6}>
        <Group justify="space-between" gap="xs" align="flex-start">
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
          <b>{fr.alert.reason} :</b> {alertReason(a)}
        </Text>

        {a.capacity_pct != null && (
          <Text size="sm" c="orange.8">
            {fr.alert.capacity(a.capacity_pct)}
          </Text>
        )}

        <LinkedEvents alert={a} eventsById={eventsById} compact={compact} />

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
