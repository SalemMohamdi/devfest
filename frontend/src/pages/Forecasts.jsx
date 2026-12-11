// Forecasts — the analytical view: the same forecast as the dashboard, with more control
// (hour or day granularity, 24 h / 7 days), short-term figures, a day-by-day table and the model's reliability
// measured on the test months. Every value comes from /forecasts, /history and /model/metrics.
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  Alert, Badge, Button, Card, Grid, Group, Loader, SegmentedControl, SimpleGrid, Stack, Table, Text, Tooltip,
} from "@mantine/core";
import { api } from "../api/client.js";
import { useAuth } from "../auth/AuthContext.jsx";
import ForecastChart from "../components/ForecastChart.jsx";
import ForecastStartFields from "../components/ForecastStartFields.jsx";
import FilterBar, { FilterSelect } from "../components/FilterBar.jsx";
import Icon from "../components/Icon.jsx";
import PageHeader from "../components/PageHeader.jsx";
import useOperationalData from "../hooks/useOperationalData.js";
import { fmtDateTime, fr, label } from "../i18n/fr.js";
import { dailyTotals, forecastWindow, modelName, pctChange, signedPct, tx } from "../utils/ops.js";
import { CHANNELS } from "./Dashboard.jsx";

const SHORT = [
  { horizon: "1h", lead: 1 },
  { horizon: "24h", lead: 24 },
  { horizon: "168h", lead: 168 },
];
const pct1 = (v) => (v == null ? fr.common.none : `${new Intl.NumberFormat("fr-FR").format(Math.round(v * 1000) / 10)} %`);

function ShortTerm({ forecast }) {
  const pts = forecast?.points ?? [];
  return (
    <SimpleGrid cols={{ base: 1, sm: 3 }} spacing="md">
      {SHORT.map(({ horizon, lead }) => {
        const p = pts.find((x) => x.lead === lead);
        const gap = p ? pctChange(p.yhat, p.normal) : null;
        return (
          <Card key={horizon}>
            <Group justify="space-between">
              <Text size="xs" c="dimmed" fw={600} tt="uppercase">
                {fr.horizonsLong[horizon]}
              </Text>
              <Badge variant="light" color="gray">
                {fr.horizons[horizon]}
              </Badge>
            </Group>
            {p ? (
              <>
                <Text size="xs" c="dimmed" mt={4}>
                  {fmtDateTime(p.ts)}
                </Text>
                <Group gap={6} align="baseline">
                  <Text fz={24} fw={700} className="tf-num">
                    {tx(p.yhat)}
                  </Text>
                  <Text size="sm" c="dimmed">
                    {fr.forecast.txPerHour}
                  </Text>
                </Group>
                <Text size="xs" c="dimmed">
                  {fr.forecast.band} : {tx(p.lo)} – {tx(p.hi)}
                </Text>
                <Text size="xs" mt={2}>
                  <Text span fw={600} c={gap >= 10 ? "satim.7" : "dimmed"}>
                    {signedPct(gap, 1)}
                  </Text>{" "}
                  {fr.alert.vsNormal} ({tx(p.normal)})
                  {p.is_peak && (
                    <Badge size="xs" color="satim" ml={6}>
                      {fr.forecast.peak}
                    </Badge>
                  )}
                </Text>
              </>
            ) : (
              <Text size="sm" c="dimmed" mt="xs">
                {fr.common.none}
              </Text>
            )}
          </Card>
        );
      })}
    </SimpleGrid>
  );
}

function Reliability({ metrics, error }) {
  if (error || !metrics?.horizons?.length) {
    return (
      <Text size="sm" c="dimmed">
        {fr.ui.forecastsPage.unavailable}
      </Text>
    );
  }
  const P = fr.ui.forecastsPage;
  const hasAlertMetrics = metrics.horizons.some((h) => h.false_alarm_rate);
  return (
    <Table verticalSpacing={6} fz="sm">
      <Table.Thead>
        <Table.Tr>
          <Table.Th>{fr.alert.horizon}</Table.Th>
          <Table.Th>
            <Tooltip label={P.errorHelp} withArrow multiline w={240}>
              <span>{P.error} ⓘ</span>
            </Tooltip>
          </Table.Th>
          <Table.Th>
            <Tooltip label={P.coverageHelp} withArrow multiline w={240}>
              <span>{P.coverage} ⓘ</span>
            </Tooltip>
          </Table.Th>
          {hasAlertMetrics && <Table.Th>
            <Tooltip label={P.falseAlarmsHelp} withArrow multiline w={240}>
              <span>{P.falseAlarms} ⓘ</span>
            </Tooltip>
          </Table.Th>}
        </Table.Tr>
      </Table.Thead>
      <Table.Tbody>
        {metrics.horizons.map((h) => {
          const m = h.model?.wape;
          const b = h.baseline?.wape;
          const gain = m != null && b ? Math.round((1 - m / b) * 100) : null;
          return (
            <Table.Tr key={h.horizon}>
              <Table.Td fw={600}>{label("horizons", h.horizon)}</Table.Td>
              <Table.Td>
                <Text size="sm" fw={600} className="tf-num">
                  {pct1(m)}{" "}
                  <Text span size="xs" c="dimmed" fw={400}>
                    ({P.baseline} {pct1(b)})
                  </Text>
                </Text>
                {gain > 0 && (
                  <Text size="xs" c="green.7">
                    {P.better(gain)}
                  </Text>
                )}
              </Table.Td>
              <Table.Td className="tf-num">{pct1(h.coverage_80)}</Table.Td>
              {hasAlertMetrics && <Table.Td className="tf-num">
                {pct1(h.false_alarm_rate?.model)}{" "}
                <Text span size="xs" c="dimmed">
                  ({P.baseline} {pct1(h.false_alarm_rate?.baseline)})
                </Text>
              </Table.Td>}
            </Table.Tr>
          );
        })}
      </Table.Tbody>
    </Table>
  );
}

export default function Forecasts() {
  const { user } = useAuth();
  const isCentral = user.role === "central_admin";
  const [bankId, setBankId] = useState(isCentral ? "ALL" : undefined);
  const [channel, setChannel] = useState("ALL");
  const [hours, setHours] = useState(168);
  const [startAt, setStartAt] = useState("");
  const [daily, setDaily] = useState(false);
  const [metrics, setMetrics] = useState(null);
  const [metricsError, setMetricsError] = useState(null);

  const { meta, banks, history, forecast, events, loading, error } = useOperationalData({ bankId, channel, hours, startAt });

  useEffect(() => {
    api.getModelMetrics().then(setMetrics).catch((err) => setMetricsError(err.message));
  }, []);

  const win = useMemo(() => forecastWindow(forecast, hours), [forecast, hours]);
  const days = useMemo(() => dailyTotals(win), [win]);
  const shownEvents = useMemo(
    () =>
      (events ?? [])
        .filter((e) => e.status !== "rejete")
        .filter((e) => e.source === "calendar" || !bankId || bankId === "ALL" || e.bank_id === bankId)
        .filter((e) => channel === "ALL" || !e.channels?.length || e.channels.includes(channel)),
    [events, bankId, channel],
  );
  const P = fr.ui.forecastsPage;

  return (
    <Stack gap="md">
      <PageHeader title={fr.nav.forecasts} subtitle={P.subtitle} />

      <FilterBar title={fr.filters.scope} active={Number(isCentral && bankId !== "ALL") + Number(channel !== "ALL") + Number(Boolean(startAt))}
                 onReset={() => { if (isCentral) setBankId("ALL"); setChannel("ALL"); setStartAt(""); }}>
        {isCentral && (
          <FilterSelect label={fr.filters.bank} value={bankId} clearable={false} allowDeselect={false} onChange={setBankId}
                        data={[{ value: "ALL", label: fr.filters.all }, ...banks.map((b) => ({ value: b.bank_id, label: b.bank_id }))]} />
        )}
        <FilterSelect label={fr.filters.channel} value={channel} clearable={false} allowDeselect={false} onChange={setChannel}
                      data={CHANNELS.map((c) => ({ value: c, label: label("channels", c) }))} />
        <ForecastStartFields startAt={startAt} meta={meta} onChange={setStartAt} />
      </FilterBar>

      {error && <Alert color="red">{error}</Alert>}

      <div>
        <Text className="tf-card-title" mb="xs">
          {P.shortTerm}
        </Text>
        <ShortTerm forecast={forecast} />
      </div>

      <Card>
        <Group justify="space-between" mb="xs" wrap="wrap" gap="xs">
          <Group gap="xs">
            <Text className="tf-card-title">{fr.ui.chart.title}</Text>
            {loading && <Loader size="xs" />}
          </Group>
          <Group gap="sm" wrap="wrap">
            <SegmentedControl size="xs" value={daily ? "day" : "hour"}
                              onChange={(v) => { setDaily(v === "day"); if (v === "day") setHours(168); }}
                              data={[{ value: "hour", label: P.hour }, { value: "day", label: P.day }]} />
            <SegmentedControl size="xs" value={String(hours)}
                              onChange={(v) => { setHours(Number(v)); if (v === "24") setDaily(false); }}
                              data={[{ value: "24", label: fr.ui.range["24"] }, { value: "168", label: fr.ui.range["168"] }]} />
            {forecast?.model && (
              <Badge variant="light" color="gray">
                {modelName(forecast.model, forecast._mock)}
              </Badge>
            )}
          </Group>
        </Group>
        {forecast ? (
          <ForecastChart history={history} forecast={forecast} events={shownEvents} hours={hours} daily={daily} height={380} />
        ) : loading ? (
          <Group justify="center" h={380}>
            <Loader />
          </Group>
        ) : <Text size="sm" c="dimmed" ta="center" py="xl">{fr.ui.chart.noData}</Text>}
        <Text size="xs" c="dimmed" mt={4}>
          {daily ? P.dayNote : fr.forecast.disclaimer}
        </Text>
        {forecast?.history_cutoff < forecast?.as_of && (
          <Text size="xs" c="dimmed">{fr.ui.observedThrough(fmtDateTime(forecast.history_cutoff))}</Text>
        )}
      </Card>

      <Grid gutter="md">
        <Grid.Col span={{ base: 12, lg: 6 }}>
          <Card h="100%">
            <Text className="tf-card-title" mb="xs">
              {P.table}
            </Text>
            <Table verticalSpacing={6} fz="sm" highlightOnHover>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>{P.date}</Table.Th>
                  <Table.Th ta="right">{P.total}</Table.Th>
                  <Table.Th ta="right">{P.usual}</Table.Th>
                  <Table.Th ta="right">{P.gap}</Table.Th>
                  <Table.Th ta="right">{P.peakHours}</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {days.map((d) => {
                  const gap = pctChange(d.yhat, d.normal);
                  return (
                    <Table.Tr key={d.day}>
                      <Table.Td>
                        {fmtDateTime(`${d.day}T00:00:00+01:00`).slice(0, 10)}
                        {d.hours < 24 && (
                          <Text span size="xs" c="dimmed">
                            {" "}({d.hours} h)
                          </Text>
                        )}
                      </Table.Td>
                      <Table.Td ta="right" className="tf-num" fw={600}>{tx(d.yhat)}</Table.Td>
                      <Table.Td ta="right" className="tf-num" c="dimmed">{tx(d.normal)}</Table.Td>
                      <Table.Td ta="right" className="tf-num" c={gap >= 10 ? "satim.7" : gap <= -10 ? "blue.7" : undefined}>
                        {signedPct(gap, 1)}
                      </Table.Td>
                      <Table.Td ta="right">
                        {d.peakHours > 0 ? <Badge size="sm" color="satim">{d.peakHours}</Badge> : fr.common.none}
                      </Table.Td>
                    </Table.Tr>
                  );
                })}
              </Table.Tbody>
            </Table>
          </Card>
        </Grid.Col>
        <Grid.Col span={{ base: 12, lg: 6 }}>
          <Card h="100%">
            <Text className="tf-card-title">{P.reliability}</Text>
            <Text size="xs" c="dimmed" mb="xs">
              {P.reliabilityHelp}
            </Text>
            <Reliability metrics={metrics} error={metricsError} />
            <Button component={Link} to="/model" variant="subtle" size="xs" mt="sm" px={0}
                    rightSection={<Icon name="external" size={13} />}>
              {P.details}
            </Button>
          </Card>
        </Grid.Col>
      </Grid>
    </Stack>
  );
}
