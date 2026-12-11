// Alerts page (DO-4, owner: M4).
// Uses from api/client.js (M3): api.getAlerts(params), api.ackAlert(alertId, comment), api.getBanks()
// The server already limits alerts to the user's banks; the bank filter only appears when several banks are visible.
import { useEffect, useMemo, useState } from "react";
import { Alert, Button, Group, Loader, Modal, Select, SimpleGrid, Stack, Text, Textarea } from "@mantine/core";
import { useLocation, useSearchParams } from "react-router-dom";
import AlertCard from "../components/AlertCard.jsx";
import { api } from "../api/client.js";
import { fr } from "../i18n/fr.js";
import { alertReason, PRIORITY_ORDER } from "../utils/ops.js";
import PageHeader from "../components/PageHeader.jsx";

const EMPTY_FILTERS = { status: null, priority: null, horizon: null, bank_id: null };
const DEFAULT_FILTERS = { ...EMPTY_FILTERS, status: "nouvelle" };
const opts = (obj) => Object.entries(obj).map(([value, lbl]) => ({ value, label: lbl }));

export default function AlertsPage() {
  const [params] = useSearchParams();
  const highlightedId = params.get("alert");
  const { key: locationKey } = useLocation();
  const [alerts, setAlerts] = useState([]);
  const [banks, setBanks] = useState([]);
  const [events, setEvents] = useState([]);
  const [filters, setFilters] = useState(highlightedId ? EMPTY_FILTERS : DEFAULT_FILTERS);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [ackTarget, setAckTarget] = useState(null); // alert being acknowledged
  const [comment, setComment] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    api.getBanks().then(setBanks).catch(() => setBanks([]));
    api.getEvents().then(setEvents).catch(() => setEvents([]));
  }, []);

  useEffect(() => {
    setFilters(highlightedId ? EMPTY_FILTERS : DEFAULT_FILTERS);
  }, [highlightedId, locationKey]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    api.getAlerts(filters)
      .then((list) => !cancelled && setAlerts(list))
      .catch((e) => !cancelled && setError(fr.errors[e?.status] ?? fr.errors.network))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [filters]);

  // Filter again locally (mocks return everything) and sort: priority, then start time.
  const shown = useMemo(
    () =>
      alerts
        .filter((a) => Object.entries(filters).every(([k, v]) => !v || a[k] === v))
        .sort((a, b) => PRIORITY_ORDER[a.priority] - PRIORITY_ORDER[b.priority] || a.start.localeCompare(b.start)),
    [alerts, filters],
  );
  const eventsById = useMemo(() => Object.fromEntries(events.map((e) => [e.event_id, e])), [events]);
  const hasHighlightedAlert = shown.some((a) => a.alert_id === highlightedId);

  useEffect(() => {
    if (loading || !hasHighlightedAlert) return;
    const card = document.getElementById(`alert-${highlightedId}`);
    card?.scrollIntoView({ block: "center" });
    card?.focus({ preventScroll: true });
  }, [highlightedId, locationKey, hasHighlightedAlert, loading]);

  const setFilter = (key) => (value) => setFilters((f) => ({ ...f, [key]: value }));

  async function confirmAck() {
    if (!comment.trim()) return;
    setSaving(true);
    try {
      const updated = await api.ackAlert(ackTarget.alert_id, comment.trim());
      setAlerts((list) => list.map((a) => (a.alert_id === updated.alert_id ? updated : a)));
      setAckTarget(null);
      setComment("");
    } catch (e) {
      setError(fr.errors[e?.status] ?? fr.errors.network);
    } finally {
      setSaving(false);
    }
  }

  return (
    <Stack gap="md">
      <div>
        <PageHeader title={fr.nav.alerts} subtitle={fr.alert.pageSubtitle} />
      </div>

      <Group align="flex-end" gap="sm">
        <Select label={fr.filters.status} placeholder={fr.filters.all} clearable w={180}
                data={opts(fr.alert.status)} value={filters.status} onChange={setFilter("status")} />
        <Select label={fr.filters.priority} placeholder={fr.filters.all} clearable w={160}
                data={opts(fr.alert.priority)} value={filters.priority} onChange={setFilter("priority")} />
        <Select label={fr.alert.horizon} placeholder={fr.filters.all} clearable w={160}
                data={opts(fr.horizons)} value={filters.horizon} onChange={setFilter("horizon")} />
        {banks.length > 1 && (
          <Select label={fr.filters.bank} placeholder={fr.filters.all} clearable w={160}
                  data={banks.map((b) => ({ value: b.bank_id, label: b.bank_id }))}
                  value={filters.bank_id} onChange={setFilter("bank_id")} />
        )}
        <Button variant="subtle"
                onClick={() => setFilters(EMPTY_FILTERS)}>
          {fr.filters.reset}
        </Button>
        <Text size="sm" c="dimmed" ml="auto">{fr.alert.count(shown.length)}</Text>
      </Group>

      {error && <Alert color="red">{error}</Alert>}
      {!error && !loading && highlightedId && !hasHighlightedAlert && filters === EMPTY_FILTERS && (
        <Alert color="yellow">{fr.alert.unavailable}</Alert>
      )}

      {loading ? (
        <Loader />
      ) : shown.length === 0 ? (
        <Text c="dimmed">{fr.alert.noAlerts}</Text>
      ) : (
        <SimpleGrid cols={{ base: 1, lg: 2 }} spacing="md">
          {shown.map((a) => (
            <AlertCard key={a.alert_id} alert={a} eventsById={eventsById} onAck={setAckTarget}
                       highlighted={a.alert_id === highlightedId} />
          ))}
        </SimpleGrid>
      )}

      <Modal opened={!!ackTarget} onClose={() => setAckTarget(null)} title={fr.alert.ackTitle} centered>
        {ackTarget && (
          <Stack>
            <Text size="sm">
              {ackTarget.alert_id} · {ackTarget.bank_id} · {alertReason(ackTarget)}
            </Text>
            <Textarea label={fr.alert.ackComment} placeholder={fr.alert.ackPlaceholder} autosize minRows={3}
                      value={comment} onChange={(e) => setComment(e.currentTarget.value)} required />
            <Text size="xs" c="dimmed">{fr.audit.appendOnly}</Text>
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setAckTarget(null)}>{fr.common.cancel}</Button>
              <Button onClick={confirmAck} loading={saving} disabled={!comment.trim()}>{fr.alert.ack}</Button>
            </Group>
          </Stack>
        )}
      </Modal>
    </Stack>
  );
}
