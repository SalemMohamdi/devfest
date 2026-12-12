// AlertDetail — side drawer with everything about one alert, opened from an AlertCard (owner: M4).
//   key figures · reason · linked events (each with "Voir dans le calendrier") · suggested check · acknowledgement.
// The calendar link carries the alert and event ids in the URL (/calendar?alert=…&focus=…&date=…):
// the Calendar page jumps to that date and highlights the event (or the alert's period when no event is linked).
// Events are fetched with GET /events/{id}: the server answers 404 for an event the user may not see.
import { useEffect, useState } from "react";
import {
  Alert, Badge, Button, Divider, Drawer, Group, Loader, Paper, SimpleGrid, Stack, Text, Textarea, Title,
} from "@mantine/core";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client.js";
import { colors, fmtDateTime, fmtPeriod, fr, label } from "../i18n/fr.js";
import { alertReason, signedPct } from "../utils/ops.js";
import Icon from "./Icon.jsx";

function Figure({ title, children }) {
  return (
    <Paper withBorder radius="md" p="sm">
      <Text fz={11} fw={600} tt="uppercase" c="dimmed" style={{ letterSpacing: 0.4 }}>
        {title}
      </Text>
      <Text fw={650} size="sm" mt={4} className="tf-num">
        {children}
      </Text>
    </Paper>
  );
}

function Section({ icon, title, children }) {
  return (
    <Stack gap={6}>
      <Group gap={6}>
        <Icon name={icon} size={15} color="var(--tf-muted)" />
        <Text size="sm" fw={650}>
          {title}
        </Text>
      </Group>
      {children}
    </Stack>
  );
}

/** /calendar URL that highlights an event, or the alert period when eventId is null. */
export function calendarLink(alert, eventId = null, eventStart = null) {
  const q = new URLSearchParams({ alert: alert.alert_id, date: eventStart ?? alert.start });
  if (eventId) q.set("focus", eventId);
  else {
    q.set("from", alert.start);
    q.set("to", alert.end);
  }
  return `/calendar?${q.toString()}`;
}

export default function AlertDetail({ alert: a, onClose, onAcked }) {
  const navigate = useNavigate();
  const [events, setEvents] = useState({}); // id -> event | { error }
  const [comment, setComment] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  // Load the linked events each time another alert opens.
  useEffect(() => {
    setComment("");
    setError(null);
    setEvents({});
    if (!a?.linked_event_ids?.length) return;
    let cancelled = false;
    Promise.all(
      a.linked_event_ids.map((id) =>
        api.getEvent(id).then((e) => [id, e]).catch((err) => [id, { error: err.message }]),
      ),
    ).then((pairs) => !cancelled && setEvents(Object.fromEntries(pairs)));
    return () => {
      cancelled = true;
    };
  }, [a?.alert_id]); // eslint-disable-line react-hooks/exhaustive-deps

  async function ack() {
    if (!comment.trim()) return;
    setSaving(true);
    setError(null);
    try {
      const updated = await api.ackAlert(a.alert_id, comment.trim());
      onAcked?.(updated);
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  const color = a ? colors.priority[a.priority] : "gray";

  return (
    <Drawer opened={!!a} onClose={onClose} position="right" size="md" padding="lg"
            title={<Text fw={700}>{fr.alert.details}</Text>} closeButtonProps={{ "aria-label": fr.common.close }}>
      {a && (
        <Stack gap="lg">
          {/* ---- headline ---- */}
          <Stack gap={6}>
            <Group gap={6}>
              <Badge color={color} variant="filled">
                {fr.alert.priority[a.priority]}
              </Badge>
              <Badge variant="dot" color={colors.alertStatus[a.status]}>
                {fr.alert.status[a.status]}
              </Badge>
              <Badge variant="light" color="gray">
                {fr.alert.estimated}
              </Badge>
            </Group>
            <Title order={3}>{fr.alert.title}</Title>
            <Text size="sm" c="dimmed">
              {a.alert_id} · {a.run_id}
            </Text>
          </Stack>

          {/* ---- key figures ---- */}
          <SimpleGrid cols={2} spacing="sm">
            <Figure title={fr.alert.gap}>
              <Text span c={`${color}.7`} fw={750} fz="lg">
                {signedPct(a.pct_vs_normal)}
              </Text>{" "}
              <Text span size="xs" c="dimmed">
                {fr.alert.vsUsualShort}
              </Text>
            </Figure>
            <Figure title={fr.alert.horizon}>{label("horizons", a.horizon)}</Figure>
            <Figure title={fr.alert.period}>{fmtPeriod(a.start, a.end)}</Figure>
            <Figure title={fr.alert.scope}>
              {a.bank_id} · {a.channel ? label("channelsShort", a.channel) : fr.alert.bankTotal}
            </Figure>
          </SimpleGrid>
          {a.capacity_pct != null && (
            <Alert color="orange" variant="light" icon={<Icon name="gauge" size={18} />}>
              {fr.alert.capacity(a.capacity_pct)}
            </Alert>
          )}

          <Section icon="info" title={fr.alert.reason}>
            <Text size="sm">{alertReason(a)}</Text>
          </Section>

          {/* ---- linked events + calendar ---- */}
          <Section icon="calendar" title={fr.alert.linkedEvents}>
            {a.linked_event_ids?.length ? (
              a.linked_event_ids.map((id) => {
                const e = events[id];
                return (
                  <Paper key={id} withBorder radius="md" p="sm">
                    <Group justify="space-between" wrap="nowrap" align="flex-start">
                      <div style={{ minWidth: 0 }}>
                        <Text size="sm" fw={600} truncate>
                          {e && !e.error ? e.title : id}
                        </Text>
                        {e && !e.error && (
                          <Group gap={6} mt={4}>
                            <Badge size="xs" variant="light" color={colors.eventStatus[e.status] ?? "gray"}>
                              {label("eventStatus", e.status)}
                            </Badge>
                            <Text size="xs" c="dimmed" className="tf-num">
                              {id} · {fmtPeriod(e.start, e.end)}
                            </Text>
                          </Group>
                        )}
                        {e?.error && (
                          <Text size="xs" c="dimmed">
                            {e.error}
                          </Text>
                        )}
                        {!e && <Loader size="xs" mt={4} />}
                      </div>
                    </Group>
                    <Button mt="sm" size="xs" variant="light" fullWidth leftSection={<Icon name="calendar" size={14} />}
                            disabled={!!e?.error}
                            onClick={() => navigate(calendarLink(a, id, e && !e.error ? e.start : null))}>
                      {fr.alert.showInCalendar}
                    </Button>
                  </Paper>
                );
              })
            ) : (
              <Stack gap="xs">
                <Text size="sm" c="dimmed">
                  {fr.alert.linkedNone}
                </Text>
                <Button size="xs" variant="light" w="fit-content" leftSection={<Icon name="calendar" size={14} />}
                        onClick={() => navigate(calendarLink(a))}>
                  {fr.alert.showPeriod}
                </Button>
              </Stack>
            )}
          </Section>

          <Section icon="check" title={fr.alert.suggestedAction}>
            <Text size="sm">{a.suggested_action}</Text>
          </Section>

          <Divider />

          {/* ---- acknowledgement: a person decides, the comment goes to the audit log ---- */}
          {a.status === "prise_en_compte" ? (
            <Alert color="green" variant="light" title={fr.alert.ackDone}>
              <Text size="sm">
                {fr.alert.ackedBy} {a.ack_by} · {fmtDateTime(a.ack_at)}
              </Text>
              {a.ack_comment && (
                <Text size="sm" fs="italic" mt={4}>
                  « {a.ack_comment} »
                </Text>
              )}
            </Alert>
          ) : a.status === "nouvelle" ? (
            <Stack gap="xs">
              <Textarea label={fr.alert.ackComment} description={fr.alert.ackHint} placeholder={fr.alert.ackPlaceholder}
                        autosize minRows={3} value={comment} onChange={(e) => setComment(e.currentTarget.value)} required />
              {error && <Alert color="red">{error}</Alert>}
              <Button onClick={ack} loading={saving} disabled={!comment.trim()} leftSection={<Icon name="check" size={16} />}>
                {fr.alert.ack}
              </Button>
            </Stack>
          ) : null}

          <Text size="xs" c="dimmed" fs="italic">
            {fr.alert.humanDecision} {fr.forecast.estimateNote}
          </Text>
        </Stack>
      )}
    </Drawer>
  );
}
