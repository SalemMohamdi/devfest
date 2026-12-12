// Validation (FE-6): the queue of declared events waiting for a human decision (GET /events/pending).
//   - central admin: every pending event · bank admin: its own bank's "Ma banque uniquement" events
// Validators can preview one event's approval before making a decision.
// Approving makes the server re-run the bank's forecast; the dashboard shows it after a refresh.
import { useCallback, useEffect, useState } from "react";
import {
  Alert, Badge, Button, Card, Group, Loader, Modal, SimpleGrid, Stack, Text, Textarea,
} from "@mantine/core";
import { api } from "../api/client.js";
import ApprovalPreview from "../components/ApprovalPreview.jsx";
import EventDetail from "../components/EventDetail.jsx";
import { colors, fmtPeriod, fr, label } from "../i18n/fr.js";
import PageHeader from "../components/PageHeader.jsx";

function PendingCard({ event, categoryName, onPreview, onApprove, onReject, onDetails }) {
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

        <Text size="xs" c="dimmed">
          {event.event_id} · {event.created_by}
        </Text>

        <Group justify="space-between">
          <Group gap="xs">
            <Button variant="subtle" size="xs" onClick={onDetails}>
              {fr.common.details}
            </Button>
            {event.can_validate && (
              <Button variant="light" size="xs" onClick={onPreview}>
                {fr.validation.preview.button}
              </Button>
            )}
          </Group>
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
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [done, setDone] = useState(null); // last decision: {event, status}
  const [decision, setDecision] = useState(null); // {event, kind: "approve" | "reject"}
  const [comment, setComment] = useState("");
  const [saving, setSaving] = useState(false);
  const [detailId, setDetailId] = useState(null);
  const [previewEvent, setPreviewEvent] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setQueue(await api.getPendingEvents());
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
            onPreview={() => setPreviewEvent(e)}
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

      <Modal opened={Boolean(previewEvent)} onClose={() => setPreviewEvent(null)} size="xl" centered
             title={<Text fw={600}>{fr.validation.preview.title}</Text>}
             closeButtonProps={{ "aria-label": fr.common.close }}>
        {previewEvent && <ApprovalPreview key={previewEvent.event_id} event={previewEvent} onQueueChanged={load} />}
      </Modal>
      <EventDetail eventId={detailId} onClose={() => setDetailId(null)} categories={categories} />
    </Stack>
  );
}
