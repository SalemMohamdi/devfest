// Dashboard — the operator's first screen. In five seconds: current activity, expected volume,
// next expected peak (and how big), and whether an alert needs attention.
//   KPIs -> forecast chart (history flowing into the forecast) + next peaks -> upcoming events + alerts to handle.
// Every number comes from the API (history, forecasts, alerts, events). Bank roles only ever get their own
// bank: the server applies the scope. The central admin can pick a bank or "Tous" (consolidated total).
import { useEffect, useMemo, useState } from "react";
import EmptyState from "../components/EmptyState.jsx";
import FilterBar, { FilterSelect } from "../components/FilterBar.jsx";
import { Link } from "react-router-dom";
import {
  Alert, Badge, Button, Card, Grid, Group, Loader, SegmentedControl, SimpleGrid, Stack, Switch, Text, Tooltip,
} from "@mantine/core";
import { api } from "../api/client.js";
import { useAuth } from "../auth/AuthContext.jsx";
import AlertItem from "../components/AlertItem.jsx";
import ForecastChart from "../components/ForecastChart.jsx";
import Icon from "../components/Icon.jsx";
import KpiCard from "../components/KpiCard.jsx";
import PageHeader from "../components/PageHeader.jsx";
import PeakList from "../components/PeakList.jsx";
import UpcomingEvents from "../components/UpcomingEvents.jsx";
import useOperationalData from "../hooks/useOperationalData.js";
import { colors, fmtDateTime, fr, label } from "../i18n/fr.js";
import {
  PRIORITY_ORDER, forecastWindow, lastObserved, linkedIds, modelName, pctChange, peakVolume, signedPct, sumOf, tx,
  upcomingPeaks,
} from "../utils/ops.js";

export const CHANNELS = ["ALL", "TPE", "GAB", "ECOMMERCE", "MOBILE", "GUICHET"];

const pct0 = (v) => (v == null ? fr.common.none : `${Math.round(v * 100)} %`);

/** One line of model quality for the chart's horizon (+24 h or +7 days), measured on the test months. */
function ModelQualityLine({ metrics, hours }) {
  const h = metrics?.horizons?.find((x) => x.horizon === (hours === 24 ? "24h" : "168h"));
  if (!h) return null;
  const Q = fr.ui.quality;
  return (
    <Group gap="md" mt={6} wrap="wrap">
      <Text size="xs" fw={600}>
        {Q.title(label("horizons", h.horizon))}
      </Text>
      <Text size="xs" className="tf-num">
        {Q.error} {pct0(h.model?.wape)} <Text span c="dimmed">({Q.baseline} {pct0(h.baseline?.wape)})</Text>
      </Text>
      <Text size="xs" className="tf-num">
        {Q.recall} {pct0(h.peak_recall?.model)}
      </Text>
      <Text size="xs" className="tf-num">
        {Q.falseAlarms} {pct0(h.false_alarm_rate?.model)}
      </Text>
      <Text size="xs" component={Link} to="/model" c="satim.7">
        {Q.details}
      </Text>
    </Group>
  );
}

/** Green when lower or close, red when clearly higher: used for "vs usual" comparisons. */
const trendColor = (pct) => (pct == null ? "dimmed" : pct >= 10 ? "satim.7" : pct <= -10 ? "blue.7" : "green.7");

function Trend({ pct, text }) {
  return (
    <Group gap={4} wrap="nowrap">
      {pct != null && <Icon name={pct >= 0 ? "arrowUp" : "arrowDown"} size={13} color="currentColor" />}
      <Text size="xs" c={trendColor(pct)} fw={600} className="tf-num" style={{ whiteSpace: "nowrap" }}>
        {signedPct(pct, 1)}
      </Text>
      <Text size="xs" c="dimmed" lineClamp={1}>
        {text}
      </Text>
    </Group>
  );
}

export default function Dashboard() {
  const { user } = useAuth();
  const isCentral = user.role === "central_admin";
  const [bankId, setBankId] = useState(isCentral ? "ALL" : undefined);
  const [channel, setChannel] = useState("ALL");
  const [hours, setHours] = useState(168);
  const [scenario, setScenario] = useState(false);
  const [category, setCategory] = useState(null); // event category filter (null = all)
  const [metrics, setMetrics] = useState(null);

  const { meta, banks, history, forecast, alerts, events, loading, error, reload } = useOperationalData({
    bankId, channel, hours, scenario,
  });
  const asOf = meta?.as_of;

  // The server recomputes the forecast after every event / rule change. When the user comes back to this
  // tab (e.g. after approving an event in another tab), fetch it again so the screen is never left stale.
  useEffect(() => {
    const onVisible = () => document.visibilityState === "visible" && reload();
    document.addEventListener("visibilitychange", onVisible);
    return () => document.removeEventListener("visibilitychange", onVisible);
  }, [reload]);

  // Model quality on the held-out test months (GET /model/metrics). Optional: the line is hidden if missing.
  useEffect(() => {
    api.getModelMetrics().then(setMetrics).catch(() => setMetrics(null));
  }, []);

  // --- derived figures (all from API data) ---
  const obs = useMemo(() => lastObserved(history), [history]);
  const win = useMemo(() => forecastWindow(forecast, hours), [forecast, hours]);
  const expected = sumOf(win, "yhat");
  const usual = sumOf(win, "normal");
  const myAlerts = useMemo(
    () => (alerts ?? []).filter((a) => !bankId || bankId === "ALL" || a.bank_id === bankId),
    [alerts, bankId],
  );
  const peaks = useMemo(() => upcomingPeaks(myAlerts, { channel, asOf, hours }), [myAlerts, channel, asOf, hours]);
  const nextPeak = peaks[0];
  const toHandle = useMemo(
    () =>
      myAlerts
        .filter((a) => a.status === "nouvelle" && (channel === "ALL" || a.channel === channel))
        .sort((a, b) => PRIORITY_ORDER[a.priority] - PRIORITY_ORDER[b.priority] || (a.start < b.start ? -1 : 1)),
    [myAlerts, channel],
  );
  const shownEvents = useMemo(
    () =>
      (events ?? [])
        .filter((e) => e.status !== "rejete")
        .filter((e) => e.source === "calendar" || !bankId || bankId === "ALL" || e.bank_id === bankId)
        .filter((e) => channel === "ALL" || !e.channels?.length || e.channels.includes(channel))
        .filter((e) => !category || e.category === category)
        .sort((a, b) => (a.start < b.start ? -1 : 1)),
    [events, bankId, channel, category],
  );
  const eventsById = useMemo(() => Object.fromEntries((events ?? []).map((e) => [e.event_id, e])), [events]);

  const scopeLabel = isCentral ? (bankId === "ALL" ? fr.filters.all : bankId) : user.bank_id;
  const first = loading && !forecast;

  return (
    <Stack gap="md">
      <PageHeader
        title={fr.nav.dashboard}
        subtitle={`${fr.filters.bank} : ${scopeLabel} · ${label("channels", channel)}${asOf ? ` · ${fr.app.asOf} ${fmtDateTime(asOf)}` : ""}`}
      >
        <Tooltip label={fr.forecast.autoRefresh} multiline w={320} withArrow>
          <Badge variant="light" color="green" leftSection={<Icon name="activity" size={12} />}>
            {fr.ui.autoRefreshBadge}
          </Badge>
        </Tooltip>
      </PageHeader>

      <FilterBar title={fr.filters.scope}
                 active={(isCentral && bankId !== "ALL" ? 1 : 0) + (channel !== "ALL" ? 1 : 0) + (category ? 1 : 0)}
                 onReset={() => { if (isCentral) setBankId("ALL"); setChannel("ALL"); setCategory(null); }}>
        {isCentral && (
          <FilterSelect label={fr.filters.bank} value={bankId} clearable={false} allowDeselect={false} onChange={setBankId}
                        data={[{ value: "ALL", label: fr.filters.all }, ...banks.map((b) => ({ value: b.bank_id, label: b.bank_id }))]} />
        )}
        <FilterSelect label={fr.filters.channel} value={channel} clearable={false} allowDeselect={false} onChange={setChannel}
                      data={CHANNELS.map((c) => ({ value: c, label: label("channels", c) }))} />
        <FilterSelect label={fr.filters.category} value={category} onChange={setCategory}
                      data={(meta?.categories ?? []).map((c) => ({ value: c.code, label: c.label_fr }))} />
      </FilterBar>

      {error && <Alert color="red">{error}</Alert>}

      {/* ---- the four key figures ---- */}
      <SimpleGrid cols={{ base: 1, sm: 2, lg: 4 }} spacing="md">
        <KpiCard label={fr.ui.kpi.observed} icon="activity" loading={first}
                 value={obs ? tx(obs.value) : fr.common.none} unit={obs ? fr.forecast.txPerHour : null}>
          {obs ? (
            <Stack gap={2}>
              <Text size="xs" c="dimmed">
                {fr.ui.kpi.observedSub} · {fmtDateTime(obs.ts)}
              </Text>
              {obs.ref != null ? (
                <Trend pct={pctChange(obs.value, obs.ref)} text={fr.ui.kpi.vsLastWeek} />
              ) : (
                <Text size="xs" c="dimmed">
                  {fr.ui.kpi.lastWeekMissing}
                </Text>
              )}
            </Stack>
          ) : (
            <Text size="xs" c="dimmed">
              {fr.ui.kpi.noObserved}
            </Text>
          )}
        </KpiCard>

        <KpiCard label={fr.ui.kpi.forecast(hours)} icon="chart" color="satim" loading={first}
                 value={win.length ? tx(expected) : fr.common.none} unit={win.length ? fr.ui.kpi.forecastUnit : null}>
          <Stack gap={2}>
            <Trend pct={pctChange(expected, usual)} text={fr.ui.kpi.vsNormal} />
            <Badge size="xs" variant="light" color="gray" w="fit-content">
              {fr.ui.estimate}
            </Badge>
          </Stack>
        </KpiCard>

        <KpiCard label={fr.ui.kpi.nextPeak} icon="peak" color={nextPeak ? "satim" : "green"} accent loading={first}
                 value={nextPeak ? fmtDateTime(nextPeak.start).slice(0, 16) : fr.ui.kpi.noPeak}>
          {nextPeak ? (
            <Stack gap={2}>
              <Group gap={6} wrap="wrap">
                <Text size="sm" fw={700} c="satim.7" className="tf-num">
                  {signedPct(nextPeak.pct_vs_normal)} {fr.alert.vsNormal}
                </Text>
              </Group>
              <Text size="xs" c="dimmed" lineClamp={1}>
                {nextPeak.channel ? label("channelsShort", nextPeak.channel) : fr.alert.bankTotal}
                {isCentral ? ` · ${nextPeak.bank_id}` : ""}
                {peakVolume(nextPeak) != null && ` · ${fr.ui.peaks.max} ${tx(peakVolume(nextPeak))} ${fr.forecast.txPerHour}`}
              </Text>
              {linkedIds(nextPeak).length > 0 && (
                <Text size="xs" lineClamp={1}>
                  {fr.ui.peaks.event} : {linkedIds(nextPeak).map((id) => eventsById[id]?.title ?? id).join(", ")}
                </Text>
              )}
            </Stack>
          ) : (
            <Text size="xs" c="dimmed">
              {fr.ui.kpi.noPeakSub}
            </Text>
          )}
        </KpiCard>

        <KpiCard label={fr.ui.kpi.alerts} icon="bell" color={toHandle.length ? colors.priority[toHandle[0].priority] : "green"}
                 loading={first} value={toHandle.length}
                 footer={
                   <Button component={Link} to="/alerts" size="compact-xs" variant="subtle" w="fit-content" px={0}>
                     {fr.ui.kpi.seeAlerts} →
                   </Button>
                 }>
          {toHandle.length ? (
            <Group gap={6}>
              <Text size="xs" c="dimmed">
                {fr.ui.kpi.highest}
              </Text>
              <Badge size="sm" color={colors.priority[toHandle[0].priority]}>
                {fr.alert.priority[toHandle[0].priority]}
              </Badge>
            </Group>
          ) : (
            <Text size="xs" c="green.7">
              {fr.ui.kpi.alertsNone}
            </Text>
          )}
        </KpiCard>
      </SimpleGrid>

      {/* ---- forecast chart + next peaks ---- */}
      <Grid gutter="md">
        <Grid.Col span={{ base: 12, lg: 8 }}>
          <Card h="100%">
            <Group justify="space-between" mb="xs" wrap="wrap" gap="xs">
              <Group gap="xs">
                <Text className="tf-card-title">{fr.ui.chart.title}</Text>
                {loading && <Loader size="xs" />}
              </Group>
              <Group gap="sm" wrap="wrap">
                <SegmentedControl size="xs" value={String(hours)} onChange={(v) => setHours(Number(v))}
                                  data={[{ value: "24", label: fr.ui.range["24"] }, { value: "168", label: fr.ui.range["168"] }]} />
                <Switch size="xs" label={fr.forecast.scenario} checked={scenario}
                        onChange={(e) => setScenario(e.currentTarget.checked)} />
                {forecast?.model && (
                  <Tooltip label={fr.ui.model.help} withArrow>
                    <Badge variant="light" color="gray">
                      {modelName(forecast.model, forecast._mock)}
                    </Badge>
                  </Tooltip>
                )}
              </Group>
            </Group>
            {forecast ? (
              <ForecastChart history={history} forecast={forecast} events={shownEvents} hours={hours} height={340} />
            ) : (
              <Group justify="center" h={340}>
                <Loader />
              </Group>
            )}
            <Text size="xs" c="dimmed" mt={4}>
              {fr.forecast.disclaimer}
            </Text>
            <ModelQualityLine metrics={metrics} hours={hours} />
          </Card>
        </Grid.Col>
        <Grid.Col span={{ base: 12, lg: 4 }}>
          <Card h="100%">
            <Text className="tf-card-title">{fr.ui.peaks.title}</Text>
            <Text size="xs" c="dimmed" mb="xs">
              {fr.ui.peaks.subtitle}
            </Text>
            <PeakList peaks={peaks} eventsById={eventsById} showBank={isCentral} />
          </Card>
        </Grid.Col>
      </Grid>

      {/* ---- events + alerts ---- */}
      <Grid gutter="md">
        <Grid.Col span={{ base: 12, lg: 7 }}>
          <Card h="100%">
            <Group justify="space-between" mb={4} wrap="wrap">
              <div>
                <Text className="tf-card-title">{fr.ui.events.title}</Text>
                <Text size="xs" c="dimmed">
                  {fr.ui.events.subtitle}
                </Text>
              </div>
              <Group gap="xs">
                <Button component={Link} to="/calendar" size="xs" variant="default" leftSection={<Icon name="calendar" size={14} />}>
                  {fr.ui.events.calendar}
                </Button>
                <Button component={Link} to="/declare" size="xs" leftSection={<Icon name="plus" size={14} />}>
                  {fr.ui.events.add}
                </Button>
              </Group>
            </Group>
            <UpcomingEvents events={shownEvents} categories={meta?.categories ?? []}
                            explanations={forecast?.explanations ?? []} peaks={peaks} showBank={isCentral} />
          </Card>
        </Grid.Col>
        <Grid.Col span={{ base: 12, lg: 5 }}>
          <Card h="100%">
            <Group justify="space-between" mb={4}>
              <Group gap="xs">
                <Text className="tf-card-title">{fr.ui.alertsPanel.title}</Text>
                <Badge variant="light" color={toHandle.length ? "satim" : "green"}>
                  {toHandle.length}
                </Badge>
              </Group>
              <Button component={Link} to="/alerts" size="xs" variant="default">
                {fr.ui.alertsPanel.all}
              </Button>
            </Group>
            {toHandle.length === 0 ? (
              <EmptyState icon="bell" tone="ok" text={fr.ui.alertsPanel.empty} />
            ) : (
              <Stack gap={0}>
                {toHandle.slice(0, 4).map((a) => (
                  <AlertItem key={a.alert_id} alert={a} showBank={isCentral} />
                ))}
              </Stack>
            )}
            <Text size="xs" c="dimmed" fs="italic" mt="xs">
              {fr.alert.humanDecision}
            </Text>
          </Card>
        </Grid.Col>
      </Grid>
    </Stack>
  );
}
