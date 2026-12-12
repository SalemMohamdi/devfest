// Saved benchmark results and replay forecasts from the API.
import { useEffect, useMemo, useState } from "react";
import {
  Alert, Badge, Card, Group, Loader, Progress, SegmentedControl, SimpleGrid, Stack, Table, Text, useMantineTheme,
} from "@mantine/core";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api/client.js";
import { useAuth } from "../auth/AuthContext.jsx";
import ForecastChart from "../components/ForecastChart.jsx";
import { featureLabel, fr, label } from "../i18n/fr.js";
import PageHeader from "../components/PageHeader.jsx";
import { modelName } from "../utils/ops.js";

// Replay origin: one week before the demo clock, so the 168 forecast hours all have observed values.
const REPLAY_AS_OF = "2026-10-24T23:00:00+01:00";
const HORIZONS = ["1h", "24h", "168h"];
const TOP_FEATURES = 10;

const pct = (x) => (x == null ? fr.common.none : `${(x * 100).toFixed(1).replace(".", ",")} %`);
const tx = (x) => (x == null ? fr.common.none : Math.round(x).toLocaleString("fr-FR"));
const ddmmyyyy = (d) => (d ? `${d.slice(8, 10)}/${d.slice(5, 7)}/${d.slice(0, 4)}` : fr.common.none);

/** "27,8 % → 17,6 %", the better side in bold. lowerIsBetter decides which side is better. */
function Compare({ base, model, fmt, lowerIsBetter = true }) {
  if (base == null && model == null) return fr.common.none;
  const modelBetter = base != null && model != null && (lowerIsBetter ? model < base : model > base);
  return (
    <Text size="sm" span>
      <Text span fw={modelBetter ? 400 : 700}>{fmt(base)}</Text>
      {" → "}
      <Text span fw={modelBetter ? 700 : 400}>{fmt(model)}</Text>
    </Text>
  );
}

function channelRows(byChannel, horizon) {
  return (byChannel ?? [])
    .filter((r) => !r.horizon || r.horizon === horizon)
    .map((r) => ({
      channel: label("channelsShort", r.channel),
      baseline: r.baseline?.wape ?? r.baseline_wape ?? null,
      model: r.model?.wape ?? r.model_wape ?? null,
    }));
}

export default function ModelQuality() {
  const theme = useMantineTheme();
  const { user } = useAuth();
  const [metrics, setMetrics] = useState(null);
  const [replay, setReplay] = useState(null);
  const [error, setError] = useState(null);
  const [replayError, setReplayError] = useState(null);
  const [horizon, setHorizon] = useState("1h");

  useEffect(() => {
    api.getModelMetrics().then(setMetrics).catch((err) => setError(err.message));
    // Bank roles: the server uses their own bank. Central admin: the all-banks total.
    const bank_id = user.role === "central_admin" ? "ALL" : undefined;
    api
      .getForecast({ bank_id, channel: "ALL", horizon: 168, as_of: REPLAY_AS_OF })
      .then(setReplay)
      .catch((err) => setReplayError(err.message));
  }, [user.role]);

  const rows = useMemo(() => {
    const byH = Object.fromEntries((metrics?.horizons ?? []).map((h) => [h.horizon, h]));
    return HORIZONS.filter((h) => byH[h]).map((h) => byH[h]);
  }, [metrics]);
  const channels = useMemo(() => channelRows(metrics?.by_channel, horizon), [metrics, horizon]);
  const features = useMemo(
    () =>
      (metrics?.feature_importance ?? [])
        .filter((f) => !f.horizon || f.horizon === horizon)
        .sort((a, b) => b.gain - a.gain)
        .slice(0, TOP_FEATURES),
    [metrics, horizon],
  );

  if (error) {
    return (
      <Stack>
        <PageHeader title={fr.model.title} />
        <Alert color="yellow">{error}</Alert>
      </Stack>
    );
  }
  if (!metrics) return <Loader m="xl" />;

  const split = metrics.split ?? {};
  const benchmarkModel = metrics.model_version ? modelName(metrics.model_version) : fr.model.modelName;
  const hasAlertMetrics = rows.some((h) => h.peak_recall || h.false_alarm_rate);
  const maxGain = features[0]?.gain || 1;

  return (
    <Stack gap="md">
      <Group justify="space-between" align="flex-end">
        <div>
          <PageHeader title={fr.model.title} />
          <Text c="dimmed" size="sm">
            {fr.model.baselineName} → {benchmarkModel}
          </Text>
        </div>
        {metrics._mock && <Badge color="orange">MOCK</Badge>}
      </Group>

      <Card withBorder radius="md" padding="md">
        <Text fw={600} mb="xs">
          {fr.model.protocol}
        </Text>
        <SimpleGrid cols={{ base: 1, sm: 3 }}>
          {["train", "val", "test"].map((k) => (
            <div key={k}>
              <Text size="xs" c="dimmed">
                {fr.model.split[k]}
              </Text>
              <Text size="sm" fw={500}>
                {ddmmyyyy(split[k]?.[0])} → {ddmmyyyy(split[k]?.[1])}
              </Text>
            </div>
          ))}
        </SimpleGrid>
      </Card>

      <Card withBorder radius="md" padding="md">
        <Table.ScrollContainer minWidth={760}>
          <Table striped verticalSpacing="xs">
            <Table.Thead>
              <Table.Tr>
                <Table.Th />
                <Table.Th>{fr.model.wape}</Table.Th>
                <Table.Th>{fr.model.mae}</Table.Th>
                {hasAlertMetrics && <Table.Th>{fr.model.peakRecall}</Table.Th>}
                {hasAlertMetrics && <Table.Th>{fr.model.falseAlarm}</Table.Th>}
                <Table.Th>{fr.model.coverage}</Table.Th>
                <Table.Th>{fr.model.selected}</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {rows.map((h) => (
                <Table.Tr key={h.horizon}>
                  <Table.Td fw={600}>{label("horizons", h.horizon)}</Table.Td>
                  <Table.Td><Compare base={h.baseline?.wape} model={h.model?.wape} fmt={pct} /></Table.Td>
                  <Table.Td><Compare base={h.baseline?.mae} model={h.model?.mae} fmt={tx} /></Table.Td>
                  {hasAlertMetrics && <Table.Td>
                    <Compare base={h.peak_recall?.baseline} model={h.peak_recall?.model} fmt={pct} lowerIsBetter={false} />
                  </Table.Td>}
                  {hasAlertMetrics && <Table.Td>
                    <Compare base={h.false_alarm_rate?.baseline} model={h.false_alarm_rate?.model} fmt={pct} />
                  </Table.Td>}
                  <Table.Td>{pct(h.coverage_80)}</Table.Td>
                  <Table.Td>
                    <Badge variant="light" color={h.selected === "baseline" ? "gray" : "satim"}>
                      {h.selected === "baseline" ? fr.model.baselineName : h.selected ? benchmarkModel : fr.common.none}
                    </Badge>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      </Card>

      <Group justify="flex-end">
        <SegmentedControl
          size="xs"
          value={horizon}
          onChange={setHorizon}
          data={HORIZONS.map((h) => ({ value: h, label: label("horizons", h) }))}
        />
      </Group>

      <SimpleGrid cols={{ base: 1, lg: 2 }} spacing="md">
        <Card withBorder radius="md" padding="md">
          <Text fw={600} mb="xs">
            {fr.model.wapeByChannel} · {label("horizons", horizon)}
          </Text>
          {channels.length ? <ResponsiveContainer width="100%" height={280}>
            <BarChart data={channels} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" vertical={false} />
              <XAxis dataKey="channel" fontSize={11} interval={0} />
              <YAxis tickFormatter={pct} fontSize={11} width={58} />
              <Tooltip formatter={pct} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Bar dataKey="baseline" name={fr.model.baselineName} fill={theme.colors.gray[5]} />
              <Bar dataKey="model" name={benchmarkModel} fill={theme.colors.satim[6]} />
            </BarChart>
          </ResponsiveContainer> : <Text size="sm" c="dimmed">{fr.ui.chart.noData}</Text>}
        </Card>

        <Card withBorder radius="md" padding="md">
          <Text fw={600}>
            {fr.model.featureImportance} · {label("horizons", horizon)}
          </Text>
          <Text size="xs" c="dimmed" mb="sm">{fr.model.featureMethod}</Text>
          <Stack gap={8}>
            {features.map((f) => (
              <Group key={f.feature} gap="xs" wrap="nowrap">
                <Text size="xs" title={f.feature} style={{ flex: "1 1 55%" }}>
                  {featureLabel(f.feature)}
                </Text>
                <Progress value={f.gain / maxGain * 100} color="satim" size="sm"
                          style={{ flex: "1 1 28%" }} aria-hidden="true" />
                <Text size="xs" c="dimmed" miw={48} ta="right">
                  {pct(f.gain)}
                </Text>
              </Group>
            ))}
          </Stack>
        </Card>
      </SimpleGrid>

      <Card withBorder radius="md" padding="md">
        <Group justify="space-between" mb="xs">
          <Text fw={600}>{fr.forecast.replay}</Text>
          {replay?.model && (
            <Badge variant="light" color="gray">
              {modelName(replay.model, replay._mock)}
            </Badge>
          )}
        </Group>
        {replayError ? (
          <Alert color="yellow">{replayError}</Alert>
        ) : replay ? (
          <ForecastChart history={null} forecast={replay} height={320} />
        ) : (
          <Loader m="md" />
        )}
      </Card>

      <Text size="xs" c="dimmed">
        {fr.forecast.disclaimer}
      </Text>
    </Stack>
  );
}
