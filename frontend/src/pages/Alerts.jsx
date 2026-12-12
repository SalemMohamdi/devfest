// Alerts page (DO-4, owner: M4). Compact cards; a click opens AlertDetail (reason, linked events, calendar link, ack).
// Card columns follow the width actually available (sidebar open or not), not the screen width.
// Uses from api/client.js (M3): api.getAlerts(params), api.ackAlert(alertId, comment), api.getBanks()
// The server already limits alerts to the user's banks; the bank filter only appears when several banks are visible.
import { useEffect, useMemo, useState } from "react";
import { Alert, Center, Loader, SimpleGrid, Stack } from "@mantine/core";
import { useLocation, useSearchParams } from "react-router-dom";
import AlertCard from "../components/AlertCard.jsx";
import AlertDetail from "../components/AlertDetail.jsx";
import EmptyState from "../components/EmptyState.jsx";
import FilterBar, { FilterSelect, countActive } from "../components/FilterBar.jsx";
import ListPagination from "../components/ListPagination.jsx";
import { api } from "../api/client.js";
import { fr } from "../i18n/fr.js";
import { PRIORITY_ORDER } from "../utils/ops.js";
import PageHeader from "../components/PageHeader.jsx";

const PAGE_SIZE = 12; // 4 rows of 3 cards on a wide screen
const EMPTY_FILTERS = { status: null, priority: null, horizon: null, bank_id: null };
const DEFAULT_FILTERS = { ...EMPTY_FILTERS, status: "nouvelle" };
const opts = (obj) => Object.entries(obj).map(([value, lbl]) => ({ value, label: lbl }));

export default function AlertsPage() {
  const [params, setParams] = useSearchParams();
  const highlightedId = params.get("alert") ?? params.get("open");
  const { key: locationKey } = useLocation();
  const [alerts, setAlerts] = useState([]);
  const [banks, setBanks] = useState([]);
  const [events, setEvents] = useState([]);
  const [filters, setFilters] = useState(highlightedId ? EMPTY_FILTERS : DEFAULT_FILTERS);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [openId, setOpenId] = useState(params.get("open")); // alert whose details drawer is open (?open= from the bell)
  const [page, setPage] = useState(1);

  useEffect(() => {
    api.getBanks().then(setBanks).catch(() => setBanks([]));
    api.getEvents().then(setEvents).catch(() => setEvents([]));
  }, []);

  useEffect(() => {
    setFilters(highlightedId ? EMPTY_FILTERS : DEFAULT_FILTERS);
    setPage(1);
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
  const highlightedIndex = shown.findIndex((a) => a.alert_id === highlightedId);
  const highlightedPage = highlightedIndex >= 0 ? Math.floor(highlightedIndex / PAGE_SIZE) + 1 : null;
  const pages = Math.max(1, Math.ceil(shown.length / PAGE_SIZE));
  const current = Math.min(page, pages);
  const pageItems = shown.slice((current - 1) * PAGE_SIZE, current * PAGE_SIZE);

  useEffect(() => {
    if (!loading && highlightedPage) setPage(highlightedPage);
  }, [highlightedId, locationKey, highlightedPage, loading]);

  useEffect(() => {
    if (loading || openId || highlightedPage !== current) return;
    const card = document.getElementById(`alert-${highlightedId}`);
    card?.scrollIntoView({ block: "center" });
    card?.focus({ preventScroll: true });
  }, [highlightedId, highlightedPage, current, locationKey, loading, openId]);

  const setFilter = (key) => (value) => {
    setFilters((f) => ({ ...f, [key]: value }));
    setPage(1);
  };

  // Acknowledged in the drawer: update the list in place; the drawer stays open on the updated alert.
  const onAcked = (updated) => setAlerts((list) => list.map((a) => (a.alert_id === updated.alert_id ? updated : a)));
  const opened = alerts.find((a) => a.alert_id === openId) ?? null;

  // Opened from the notification bell (?open=ALR_…): show that alert, then clean the URL.
  useEffect(() => {
    const id = params.get("open");
    if (!id) return;
    setOpenId(id);
    const next = new URLSearchParams(params);
    next.delete("open");
    if (!next.has("alert")) next.set("alert", id);
    setParams(next, { replace: true });
  }, [params, setParams]);

  return (
    <Stack gap="md">
      <div>
        <PageHeader title={fr.nav.alerts} subtitle={fr.alert.pageSubtitle} />
      </div>

      <FilterBar active={countActive(filters)} onReset={() => { setFilters(EMPTY_FILTERS); setPage(1); }}
                 summary={fr.alert.count(shown.length)}>
        <FilterSelect label={fr.filters.status} data={opts(fr.alert.status)} value={filters.status} onChange={setFilter("status")} />
        <FilterSelect label={fr.filters.priority} data={opts(fr.alert.priority)} value={filters.priority}
                      onChange={setFilter("priority")} />
        <FilterSelect label={fr.alert.horizon} data={opts(fr.horizons)} value={filters.horizon} onChange={setFilter("horizon")} />
        {banks.length > 1 && (
          <FilterSelect label={fr.filters.bank} data={banks.map((b) => ({ value: b.bank_id, label: b.bank_id }))}
                        value={filters.bank_id} onChange={setFilter("bank_id")} />
        )}
      </FilterBar>

      {error && <Alert color="red">{error}</Alert>}
      {!error && !loading && highlightedId && highlightedIndex < 0 && filters === EMPTY_FILTERS && (
        <Alert color="yellow">{fr.alert.unavailable}</Alert>
      )}

      {loading ? (
        <Center py="xl">
          <Loader />
        </Center>
      ) : shown.length === 0 ? (
        <EmptyState icon="bell" tone="ok" text={fr.alert.noAlerts} />
      ) : (
        <SimpleGrid type="container" cols={{ base: 1, "820px": 2, "1240px": 3 }} spacing="sm">
          {pageItems.map((a) => (
            <AlertCard key={a.alert_id} alert={a} eventsById={eventsById} onOpen={(x) => setOpenId(x.alert_id)}
                       selected={a.alert_id === openId} highlighted={a.alert_id === highlightedId} />
          ))}
        </SimpleGrid>
      )}

      <ListPagination total={shown.length} page={current} pageSize={PAGE_SIZE} onChange={setPage} />

      <AlertDetail alert={opened} onClose={() => setOpenId(null)} onAcked={onAcked} />
    </Stack>
  );
}
