// Validation (FE-6): the queue of declared events waiting for a human decision (GET /events/pending).
//   - central admin: every pending event · bank admin: its own bank's "Ma banque uniquement" events
// For each event: the "si approuvé : +X %" estimate (from the forecast scenario curve, when the model gives one),
// then Approve (comment optional) or Reject (comment REQUIRED). Nothing is automatic: a person decides.
// Approving makes the server re-run the bank's forecast; the dashboard shows it after a refresh.
import { useCallback, useEffect, useState } from "react";
import {
  Alert, Badge, Button, Card, Group, Loader, Modal, SimpleGrid, Stack, Text, Textarea,
} from "@mantine/core";
import { api } from "../api/client.js";
import EventDetail from "../components/EventDetail.jsx";
import { colors, fmtPeriod, fr, label } from "../i18n/fr.js";
import PageHeader from "../components/PageHeader.jsx";

/** Estimated effect of the event if approved, in %. null = no estimate yet (outside the 7-day window).
 *  First choice: the event's own effect computed by the server (explanations of the scenario forecast) -
 *  the same number the dashboard shows. It is measured on the event's channels only.
 *  Fallback (older API / mock data without explanations): scenario curve vs forecast over the event's hours.
 *  That fallback is on the bank total, so it understates a one-channel event (BUG-01). */
function scenarioPct(forecast, event) {
  const own = (forecast?.explanations ?? []).find((x) => x.event_id === event.event_id);
  if (own && own.effect_pct != null) return Math.round(own.effect_pct);
  const pts = (forecast?.points ?? []).filter(
    (p) => p.scenario_yhat != null && p.yhat && p.ts >= event.start && p.ts <= event.end,
  );
  if (!pts.length) return null;
  const withEvent = pts.reduce((s, p) => s + p.scenario_yhat, 0);
  const without = pts.reduce((s, p) => s + p.yhat, 0);
  return Math.round((withEvent / without - 1) * 100);
}

function PendingCard({ event, categoryName, pct, onApprove, onReject, onDetails }) {
  return (
    <Card withBorder radius="md" padding="md">
      <Stack gap={8}>
        <Group justify="space-between" align="flex-start" wrap="nowrap">
          <div>
            <Text fw={600}>{event.title}</Text>
            <Text size="sm" c="dimmed">
              {event.bank_id} · {categoryName(event.category)} · {fmtPeriod(event.start, event.end)}
            </Text>
          </div>
          <Badge color={colors.eventStatus[event.status]} variant="light">
            {label("eventStatus", event.status)}
          </Badge>
        </Group>

        <Group gap={6}>
          <Badge variant="light" color={colors.impact[event.impact]}>
            {fr.eventForm.fields.impact} : {label("impact", event.impact)}
          </Badge>
          <Badge variant="outline" color="gray">
            {label("visibility", event.visibility)}
          </Badge>
          {event.visibility === "organisation_uniquement" && (
            <Badge variant="filled" color="dark">
              {fr.confidential}
            </Badge>
          )}
          {event.channels?.map((c) => (
            <Badge key={c} variant="dot" color="gray">
              {label("channelsShort", c)}
            </Badge>
          ))}
        </Group>

        {event.description && (
          <Text size="sm" lineClamp={3}>
            {event.description}
          </Text>
        )}

        {pct != null && (
          <Alert variant="light" color={pct >= 0 ? "orange" : "blue"} p="xs">
            <Text size="sm" fw={600}>
              {fr.validation.ifApproved(pct)}
            </Text>
            <Text size="xs" c="dimmed">
              {fr.forecast.estimateNote}
            </Text>
          </Alert>
        )}

        <Text size="xs" c="dimmed">
          {event.event_id} · {event.created_by}
        </Text>

        <Group justify="space-between">
          <Button variant="subtle" size="xs" onClick={onDetails}>
            {fr.common.details}
          </Button>
          <Group gap="xs">
            <Button color="red" variant="light" onClick={onReject}>
              {fr.validation.reject}
            </Button>
            <Button color="teal" onClick={onApprove}>
              {fr.validation.approve}
            </Button>
          </Group>
        </Group>
      </Stack>
    </Card>
  );
}

export default function Validation() {
  const [queue, setQueue] = useState([]);
  const [categories, setCategories] = useState([]);
  const [scenarios, setScenarios] = useState({}); // bank_id -> forecast with scenario curve
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [done, setDone] = useState(null); // last decision: {event, status}
  const [decision, setDecision] = useState(null); // {event, kind: "approve" | "reject"}
  const [comment, setComment] = useState("");
  const [saving, setSaving] = useState(false);
  const [detailId, setDetailId] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const pending = await api.getPendingEvents();
      setQueue(pending);
      // One scenario forecast per bank in the queue (an estimate only exists inside the 7-day window).
      const banks = [...new Set(pending.map((e) => e.bank_id).filter(Boolean))];
      const results = await Promise.all(
        banks.map((b) => api.getForecast({ bank_id: b, horizon: 168, scenario: true }).catch(() => null)),
      );
      setScenarios(Object.fromEntries(banks.map((b, i) => [b, results[i]])));
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
    api
      .getMeta()
      .then((m) => setCategories(m.categories ?? []))
      .catch(() => setCategories([]));
  }, [load]);

  const categoryName = (code) => categories.find((c) => c.code === code)?.label_fr ?? code;

  const open = (event, kind) => {
    setDecision({ event, kind });
    setComment("");
    setError(null);
  };

  const confirm = async () => {
    const { event, kind } = decision;
    if (kind === "reject" && !comment.trim()) return; // required, the button is disabled anyway
    setSaving(true);
    try {
      const updated =
        kind === "approve"
          ? await api.approveEvent(event.event_id, comment.trim() || undefined)
          : await api.rejectEvent(event.event_id, comment.trim());
      setDone(updated);
      setQueue((q) => q.filter((e) => e.event_id !== event.event_id));
      setDecision(null);
    } catch (err) {
      setError(err.message);
      setDecision(null);
      if (err.status === 409 || err.status === 404) load(); // already decided by someone else -> refresh
    } finally {
      setSaving(false);
    }
  };

  const isReject = decision?.kind === "reject";

  return (
    <Stack gap="md">
      <Group justify="space-between" align="flex-end">
        <PageHeader title={fr.validation.title} />
        {loading && <Loader size="sm" />}
      </Group>

      {done && (
        <Alert color={colors.eventStatus[done.status] ?? "gray"} withCloseButton onClose={() => setDone(null)}>
          <Group gap="xs">
            <Badge color={colors.eventStatus[done.status] ?? "gray"}>{label("eventStatus", done.status)}</Badge>
            <Text size="sm">
              {done.event_id} · {done.title}
            </Text>
          </Group>
          <Text size="xs" c="dimmed" mt={4}>
            {fr.eventStatusHelp[done.status]}
          </Text>
        </Alert>
      )}
      {error && (
        <Alert color="red" withCloseButton onClose={() => setError(null)}>
          {error}
        </Alert>
      )}

      {!loading && queue.length === 0 && (
        <Text c="dimmed" size="sm">
          {fr.validation.empty}
        </Text>
      )}

      <SimpleGrid cols={{ base: 1, lg: 2 }} spacing="md">
        {queue.map((e) => (
          <PendingCard
            key={e.event_id}
            event={e}
            categoryName={categoryName}
            pct={scenarioPct(scenarios[e.bank_id], e)}
            onApprove={() => open(e, "approve")}
            onReject={() => open(e, "reject")}
            onDetails={() => setDetailId(e.event_id)}
          />
        ))}
      </SimpleGrid>

      <Modal
        opened={Boolean(decision)}
        onClose={() => setDecision(null)}
        title={<Text fw={600}>{isReject ? fr.validation.reject : fr.validation.approve}</Text>}
      >
        {decision && (
          <Stack gap="sm">
            <Text size="sm" fw={500}>
              {decision.event.title}
            </Text>
            <Text size="xs" c="dimmed">
              {decision.event.bank_id} · {fmtPeriod(decision.event.start, decision.event.end)}
            </Text>
            <Textarea
              label={isReject ? fr.validation.rejectComment : fr.audit.columns.comment}
              withAsterisk={isReject}
              autosize
              minRows={3}
              maxLength={1000}
              value={comment}
              onChange={(e) => setComment(e.currentTarget.value)}
              data-autofocus
            />
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setDecision(null)}>
                {fr.common.cancel}
              </Button>
              <Button
                color={isReject ? "red" : "teal"}
                onClick={confirm}
                loading={saving}
                disabled={isReject && !comment.trim()}
              >
                {isReject ? fr.validation.reject : fr.validation.approve}
              </Button>
            </Group>
          </Stack>
        )}
      </Modal>

      <EventDetail eventId={detailId} onClose={() => setDetailId(null)} categories={categories} />
    </Stack>
  );
}
