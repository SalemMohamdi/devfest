// Dashboard (FE-3, FE-7): horizon cards, forecast chart with its 80 % band and events, filters,
// "Effet estimé" of each event (FE-7), optional "si approuvé" scenario curve, latest alerts.
// Bank users and bank admins only ever get their own bank: the server applies the scope (no bank_id sent).
// The central admin can pick a bank or "Tous" (consolidated total, bank_id=ALL).
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  Alert, Badge, Button, Card, Group, Loader, ScrollArea, SimpleGrid, Stack, Switch, Text, Title,
} from "@mantine/core";
import { api } from "../api/client.js";
import { useAuth } from "../auth/AuthContext.jsx";
import AlertCard from "../components/AlertCard.jsx";
import EventEffects from "../components/EventEffects.jsx";
import Filters from "../components/Filters.jsx";
import ForecastChart from "../components/ForecastChart.jsx";
import HorizonCards from "../components/HorizonCards.jsx";
import { colors, fmtPeriod, fr, label } from "../i18n/fr.js";
import { addDays } from "../utils/time.js";

const PRIORITY_ORDER = { haute: 0, moyenne: 1, basse: 2 };
const CARD_LEADS = { "1h": 1, "24h": 24, "168h": 168 };

/** Same shape as GET /forecasts/summary, built from the chart's own points. Used when one channel is
 *  selected (the summary endpoint only gives the bank total), so cards and chart always match. */
function summaryFromForecast(forecast) {
  const pts = forecast?.points ?? [];
  if (!pts.length) return null;
  const firstPeak = pts.find((p) => p.is_peak);
  const cards = Object.entries(CARD_LEADS).map(([horizon, lead]) => {
    const p = pts.find((x) => x.lead === lead) ?? pts[pts.length - 1];
    const window = pts.filter((x) => x.lead <= lead);
    const peak = window.find((x) => x.is_peak);
    return {
      horizon,
      yhat: p.yhat,
      lo: p.lo,
      hi: p.hi,
      normal: p.normal,
      pct_vs_normal: p.normal ? (p.yhat / p.normal - 1) * 100 : null,
      next_peak: peak ? { ts: peak.ts, yhat: peak.yhat } : null,
    };
  });
  return { bank_id: forecast.bank_id, cards, next_peak: firstPeak ?? null };
}

/** Events worth shading for this selection and window. Rejected events never count, so they are never shown. */
function eventsFor(events, { bank_id, channel, category }, myBank, from, to) {
  const bank = bank_id ?? myBank;
  return events.filter(
    (e) =>
      e.status !== "rejete" &&
      e.end >= from && e.start <= to && // all timestamps share +01:00, so string order = time order
      (!category || e.category === category) &&
      (channel === "ALL" || !e.channels?.length || e.channels.includes(channel)) &&
      (e.source === "calendar" || !bank || bank === "ALL" || e.bank_id === bank),
  );
}

export default function Dashboard() {
  const { user } = useAuth();
  const isCentral = user.role === "central_admin";
  const defaults = useMemo(
    () => ({ bank_id: isCentral ? "ALL" : null, channel: "ALL", days: 14, category: null }),
    [isCentral],
  );

  const [meta, setMeta] = useState(null);
  const [banks, setBanks] = useState([]);
  const [filters, setFilters] = useState(defaults);
  const [data, setData] = useState({ history: null, forecast: null, summary: null, events: [], alerts: [] });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [running, setRunning] = useState(false);
  const [reloadKey, setReloadKey] = useState(0); // +1 = fetch everything again (after a new run)
  const [scenario, setScenario] = useState(false); // show the "si approuvé" curve + pending events' effects

  // Reference data, once
  useEffect(() => {
    Promise.all([api.getMeta(), api.getBanks()])
      .then(([m, b]) => {
        setMeta(m);
        setBanks(b);
      })
      .catch((err) => setError(err.message));
  }, []);

  // Everything that depends on the selection
  useEffect(() => {
    if (!meta) return;
    let cancelled = false;
    const asOf = meta.as_of;
    const bank_id = isCentral ? filters.bank_id : undefined; // bank roles: the server uses their own bank
    const start = addDays(asOf, -filters.days);

    setLoading(true);
    setError(null);
    Promise.all([
      api.getHistory({ bank_id, channel: filters.channel, start, end: asOf, freq: "hour" }),
      api.getForecast({ bank_id, channel: filters.channel, horizon: 168, scenario }),
      api.getForecastSummary({ bank_id }),
      api.getEvents({ start, end: addDays(asOf, 8) }),
      api.getAlerts({ bank_id, status: "nouvelle" }),
    ])
      .then(([history, forecast, summary, events, alerts]) => {
        if (!cancelled) setData({ history, forecast, summary, events, alerts });
      })
      .catch((err) => !cancelled && setError(err.message))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [meta, filters, isCentral, reloadKey, scenario]);

  // New forecast run for the selected bank (central admin on "Tous": every bank). Audited by the server.
  const runForecast = async () => {
    setRunning(true);
    setError(null);
    try {
      const bank_id = isCentral && filters.bank_id !== "ALL" ? filters.bank_id : undefined;
      await api.runForecast(bank_id ? { bank_id } : {});
      setReloadKey((k) => k + 1);
    } catch (err) {
      setError(err.message);
    } finally {
      setRunning(false);
    }
  };

  const shownEvents = useMemo(
    () => {
      const pts = data.forecast?.points ?? [];
      if (!meta || !pts.length) return [];
      return eventsFor(data.events, filters, user.bank_id, addDays(meta.as_of, -filters.days), pts[pts.length - 1].ts);
    },
    [data.events, data.forecast, filters, user.bank_id, meta],
  );
  const latestAlerts = useMemo(
    () =>
      [...data.alerts]
        .filter((a) => filters.channel === "ALL" || !a.channel || a.channel === filters.channel)
        .sort((a, b) => PRIORITY_ORDER[a.priority] - PRIORITY_ORDER[b.priority] || (a.start < b.start ? -1 : 1))
        .slice(0, 3),
    [data.alerts, filters.channel],
  );

  const bankLabel = isCentral
    ? filters.bank_id === "ALL"
      ? fr.filters.all
      : filters.bank_id
    : user.bank_id;

  return (
    <Stack gap="md">
      <Group justify="space-between" align="flex-end">
        <div>
          <Title order={2}>{fr.nav.dashboard}</Title>
          <Text c="dimmed" size="sm">
            {fr.filters.bank} : {bankLabel} · {fr.filters.channel} : {label("channels", filters.channel)}
          </Text>
        </div>
        <Group gap="sm">
          {loading && <Loader size="sm" />}
          <Button variant="light" onClick={runForecast} loading={running} disabled={!meta}>
            {fr.forecast.run}
          </Button>
        </Group>
      </Group>

      {meta && (
        <Filters
          value={filters}
          onChange={setFilters}
          banks={banks}
          categories={meta.categories ?? []}
          asOf={meta.as_of}
          showBank={isCentral}
          defaults={defaults}
        />
      )}

      {error && <Alert color="red">{error}</Alert>}

      <HorizonCards
        summary={filters.channel === "ALL" ? data.summary : summaryFromForecast(data.forecast)}
        loading={loading && !data.summary}
      />

      <Card withBorder radius="md" padding="md">
            <Group justify="space-between" mb="xs">
              <Text fw={600}>
                {fr.forecast.observed} / {fr.forecast.forecast}
              </Text>
              <Group gap="sm">
                <Switch
                  size="xs"
                  label={fr.forecast.scenario}
                  checked={scenario}
                  onChange={(e) => setScenario(e.currentTarget.checked)}
                />
                {data.forecast?.model && (
                  <Badge variant="light" color="gray">
                    {data.forecast.model}
                  </Badge>
                )}
              </Group>
            </Group>
            {data.forecast ? (
              <ForecastChart history={data.history} forecast={data.forecast} events={shownEvents} />
            ) : (
              <Loader m="xl" />
            )}

            {shownEvents.length > 0 && (
              <ScrollArea.Autosize mah={160} mt="sm">
                <Stack gap={4}>
                  {shownEvents.map((e) => (
                    <Group key={e.event_id} gap="xs" wrap="nowrap">
                      <Badge size="sm" variant="light" color={colors.eventStatus[e.status] ?? "gray"} miw={110}>
                        {label("eventStatus", e.status)}
                      </Badge>
                      <Text size="sm" lineClamp={1} style={{ flex: 1 }}>
                        {e.title}
                      </Text>
                      <Text size="xs" c="dimmed" style={{ whiteSpace: "nowrap" }}>
                        {fmtPeriod(e.start, e.end)}
                      </Text>
                    </Group>
                  ))}
                </Stack>
              </ScrollArea.Autosize>
            )}
      </Card>

      <EventEffects explanations={data.forecast?.explanations ?? []} showBank={isCentral} />

      <Card withBorder radius="md" padding="md">
        <Group justify="space-between" mb="sm">
          <Group gap="xs">
            <Text fw={600}>{fr.nav.alerts}</Text>
            <Badge variant="light" color={data.alerts.length ? "red" : "gray"}>
              {fr.alert.count(data.alerts.length)}
            </Badge>
          </Group>
          <Button component={Link} to="/alerts" variant="light" size="xs">
            {fr.nav.alerts}
          </Button>
        </Group>
        {latestAlerts.length === 0 ? (
          <Text size="sm" c="dimmed">
            {fr.alert.noAlerts}
          </Text>
        ) : (
          <SimpleGrid cols={{ base: 1, md: 2, xl: 3 }} spacing="sm">
            {latestAlerts.map((a) => (
              <AlertCard key={a.alert_id} alert={a} compact />
            ))}
          </SimpleGrid>
        )}
      </Card>

      <Text size="xs" c="dimmed">
        {fr.forecast.disclaimer} {fr.forecast.estimateNote}
      </Text>
    </Stack>
  );
}
