// EventDetail — side drawer with one event (GET /events/{id}) and its history (GET /events/{id}/history).
// The server answers 404 for an event the user may not see: we just show the error, never guess.
// Props: eventId (null = closed), onClose, categories (from /meta, for the French category name).
import { useEffect, useRef, useState } from "react";
import {
  Alert, Badge, Button, Divider, Drawer, Group, Loader, SimpleGrid, Stack, Text, Timeline, Title, Tooltip,
} from "@mantine/core";
import { Link } from "react-router-dom";
import { api } from "../api/client.js";
import { colors, fmtDateTime, fmtPeriod, fr, label } from "../i18n/fr.js";
import { alertPath } from "../routes.js";
import { linkedIds } from "../utils/ops.js";
import Icon from "./Icon.jsx";

const ISO_RE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/;

// Audit field names (seeded rows use the CSV names, new rows the DB names) -> key in fr.eventForm.fields
const FIELD_KEY = {
  start_datetime: "start",
  end_datetime: "end",
  declared_impact: "impact",
  expected_impact: "impact",
  validation_status: "status",
  concerned_channels: "channels",
};
const fieldName = (f) => fr.eventForm.fields[FIELD_KEY[f] ?? f] ?? f;

/** Audit value -> French text: status/impact/visibility codes get their label, dates are formatted. */
function auditValue(v) {
  if (v == null || v === "") return fr.common.none;
  if (ISO_RE.test(v)) return fmtDateTime(v);
  return fr.eventStatus[v] ?? fr.impact[v] ?? fr.visibility[v] ?? v;
}

function Field({ name, children }) {
  return (
    <div>
      <Text size="xs" c="dimmed">
        {name}
      </Text>
      <Text size="sm">{children ?? fr.common.none}</Text>
    </div>
  );
}

export default function EventDetail({ eventId, onClose, categories = [], preferredAlertId, renderWhatIf }) {
  const [event, setEvent] = useState(null);
  const [history, setHistory] = useState([]);
  const [linkedAlerts, setLinkedAlerts] = useState([]);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const [whatIfOpen, setWhatIfOpen] = useState(false);
  const whatIfButton = useRef(null);
  const backButton = useRef(null);
  const restoreFocus = useRef(false);

  useEffect(() => {
    setWhatIfOpen(false);
    restoreFocus.current = false;
    if (!eventId) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    setEvent(null);
    setHistory([]);
    setLinkedAlerts([]);
    Promise.all([api.getEvent(eventId), api.getEventHistory(eventId)])
      .then(([e, h]) => {
        if (cancelled) return;
        setEvent(e);
        setHistory(h);
      })
      .catch((err) => !cancelled && setError(err.message))
      .finally(() => !cancelled && setLoading(false));
    api.getAlerts()
      .then((list) => !cancelled && setLinkedAlerts(list.filter((alert) => linkedIds(alert).includes(eventId))))
      .catch(() => !cancelled && setLinkedAlerts([]));
    return () => {
      cancelled = true;
    };
  }, [eventId]);

  useEffect(() => {
    if (whatIfOpen) backButton.current?.focus();
    else if (restoreFocus.current) {
      whatIfButton.current?.focus();
      restoreFocus.current = false;
    }
  }, [whatIfOpen]);

  const categoryName = (code) => categories.find((c) => c.code === code)?.label_fr ?? code;
  const e = event?.event_id === eventId ? event : null;
  const linkedAlert = linkedAlerts.find((alert) => alert.alert_id === preferredAlertId)
    ?? linkedAlerts.find((alert) => alert.status !== "remplacee")
    ?? linkedAlerts[0];
  const whatIf = e && renderWhatIf?.(e);
  const showWhatIf = whatIfOpen && whatIf;

  return (
    <Drawer
      opened={Boolean(eventId)}
      onClose={onClose}
      position="right"
      size={showWhatIf ? "xl" : "lg"}
      title={<Text fw={600}>{showWhatIf ? fr.whatIf.title : fr.common.details}</Text>}
    >
      {loading && <Loader m="md" />}
      {error && <Alert color="red">{error}</Alert>}

      {showWhatIf ? (
        <Stack gap="md">
          <Button ref={backButton} variant="subtle" size="xs" w="fit-content"
                  leftSection={<Icon name="chevronLeft" size={14} />}
                  onClick={() => {
                    restoreFocus.current = true;
                    setWhatIfOpen(false);
                  }}>
            {fr.whatIf.back}
          </Button>
          {whatIf}
        </Stack>
      ) : e && (
        <Stack gap="md">
          <div>
            <Group gap="xs" mb={4}>
              <Tooltip label={fr.eventStatusHelp[e.status]} multiline w={280} disabled={!fr.eventStatusHelp[e.status]}>
                <Badge color={colors.eventStatus[e.status] ?? "gray"}>{label("eventStatus", e.status)}</Badge>
              </Tooltip>
              <Badge variant="outline" color="gray">
                {label("source", e.source)}
              </Badge>
              {e.visibility === "organisation_uniquement" && (
                <Badge variant="filled" color="dark">
                  {fr.confidential}
                </Badge>
              )}
              <Text size="xs" c="dimmed">
                {e.event_id}
              </Text>
            </Group>
            <Title order={4}>{e.title}</Title>
            <Text size="sm" c="dimmed">
              {fmtPeriod(e.start, e.end)}
            </Text>
          </div>

          {(linkedAlert || whatIf) && (
            <Group gap="xs">
              {linkedAlert && (
                <Button component={Link} to={alertPath(linkedAlert.alert_id)} size="xs" variant="light"
                        leftSection={<Icon name="bell" size={16} />}>
                  {fr.alert.viewLinkedAlert}
                </Button>
              )}
              {whatIf && (
                <Button ref={whatIfButton} variant="light" size="xs"
                        leftSection={<Icon name="chart" size={16} />} onClick={() => setWhatIfOpen(true)}>
                  {fr.whatIf.title}
                </Button>
              )}
            </Group>
          )}

          {fr.eventStatusHelp[e.status] && (
            <Alert variant="light" color={colors.eventStatus[e.status] ?? "gray"} p="xs">
              <Text size="sm">{fr.eventStatusHelp[e.status]}</Text>
            </Alert>
          )}

          <SimpleGrid cols={2} spacing="sm" verticalSpacing="sm">
            <Field name={fr.eventForm.fields.category}>{categoryName(e.category)}</Field>
            <Field name={fr.filters.bank}>{e.bank_id ?? label("source", "calendar")}</Field>
            <Field name={fr.eventForm.fields.channels}>
              {e.channels?.length ? e.channels.map((c) => label("channelsShort", c)).join(", ") : null}
            </Field>
            <Field name={fr.eventForm.fields.impact}>
              {e.impact ? (
                <Badge size="sm" variant="light" color={colors.impact[e.impact]}>
                  {label("impact", e.impact)}
                </Badge>
              ) : null}
            </Field>
            <Field name={fr.eventForm.fields.visibility}>{label("visibility", e.visibility)}</Field>
            {e.confidence != null && (
              <Field name={fr.eventForm.fields.confidence}>{Math.round(e.confidence * 100)} %</Field>
            )}
            {e.scope && <Field name={fr.eventForm.fields.scope}>{e.scope}</Field>}
          </SimpleGrid>

          {e.description && <Field name={fr.eventForm.fields.description}>{e.description}</Field>}
          {e.source_comment && <Field name={fr.eventForm.fields.source_comment}>{e.source_comment}</Field>}
          <Text size="xs" c="dimmed">
            {fr.impactHelp}
          </Text>

          <Divider label={fr.common.history} labelPosition="left" />
          {history.length === 0 ? (
            <Text size="sm" c="dimmed">
              {fr.audit.empty}
            </Text>
          ) : (
            <Timeline bulletSize={14} lineWidth={2} active={history.length - 1}>
              {history.map((h) => (
                <Timeline.Item key={h.audit_id} title={fr.audit.actions[h.action] ?? h.action}>
                  <Text size="xs" c="dimmed">
                    {fmtDateTime(h.action_timestamp)} · {h.actor_user_id}
                  </Text>
                  {h.field_changed && (
                    <Text size="sm">
                      {fieldName(h.field_changed)} : {auditValue(h.old_value)} → <b>{auditValue(h.new_value)}</b>
                    </Text>
                  )}
                  {h.comment && (
                    <Text size="sm" c="dimmed" fs="italic">
                      {h.comment}
                    </Text>
                  )}
                </Timeline.Item>
              ))}
            </Timeline>
          )}
          <Text size="xs" c="dimmed">
            {fr.audit.appendOnly}
          </Text>
        </Stack>
      )}
    </Drawer>
  );
}
