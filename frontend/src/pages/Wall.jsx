// Wall — "Mur d'exploitation": a simplified full-screen view for large office screens. Read-only, large text,
// no filters. Same data and scope as the dashboard (central admin: all banks; bank roles: their own bank),
// refreshed every 5 minutes.
import { useMemo } from "react";
import { Link } from "react-router-dom";
import { Badge, Box, Button, Card, Grid, Group, Loader, Stack, Text } from "@mantine/core";
import { useAuth } from "../auth/AuthContext.jsx";
import AlertItem from "../components/AlertItem.jsx";
import ForecastChart from "../components/ForecastChart.jsx";
import Icon from "../components/Icon.jsx";
import { BrandMark } from "../components/Layout.jsx";
import useOperationalData from "../hooks/useOperationalData.js";
import { colors, fmtDateTime, fmtPeriod, fr, label } from "../i18n/fr.js";
import { PRIORITY_ORDER, lastObserved, linkedIds, pctChange, peakVolume, signedPct, tx, upcomingPeaks } from "../utils/ops.js";

export default function Wall() {
  const { user } = useAuth();
  const isCentral = user.role === "central_admin";
  const { meta, history, forecast, alerts, events, loading } = useOperationalData({
    bankId: isCentral ? "ALL" : undefined, channel: "ALL", hours: 168, refreshMs: 5 * 60 * 1000,
  });
  const asOf = meta?.as_of;
  const obs = useMemo(() => lastObserved(history), [history]);
  const peaks = useMemo(() => upcomingPeaks(alerts, { channel: "ALL", asOf, hours: 168 }), [alerts, asOf]);
  const next = peaks[0];
  const open = useMemo(
    () => (alerts ?? []).filter((a) => a.status === "nouvelle")
      .sort((a, b) => PRIORITY_ORDER[a.priority] - PRIORITY_ORDER[b.priority] || (a.start < b.start ? -1 : 1)),
    [alerts],
  );
  const upcoming = (events ?? []).filter((e) => e.status !== "rejete").sort((a, b) => (a.start < b.start ? -1 : 1));
  const byId = Object.fromEntries((events ?? []).map((e) => [e.event_id, e]));

  return (
    <Box p="lg" className="tf-main">
      <Group justify="space-between" mb="md" wrap="nowrap">
        <Group gap="sm" wrap="nowrap">
          <BrandMark size={44} />
          <div>
            <Text fw={800} fz={26} c="satim.7" lh={1.1}>
              {fr.app.name}
            </Text>
            <Text c="dimmed">
              {fr.nav.wall} · {isCentral ? fr.filters.all : user.bank_id} · {fr.app.syntheticData}
            </Text>
          </div>
        </Group>
        <Group gap="md" wrap="nowrap">
          {loading && <Loader size="sm" />}
          {asOf && (
            <Text fz={22} fw={600} className="tf-num">
              {fmtDateTime(asOf)}
            </Text>
          )}
          <Button component={Link} to="/" variant="default" leftSection={<Icon name="logout" size={16} />}>
            {fr.ui.wall.exit}
          </Button>
        </Group>
      </Group>

      <Card mb="md" bg={open.length ? "satim.0" : "green.0"} style={{ borderColor: open.length ? "var(--mantine-color-satim-3)" : "var(--mantine-color-green-3)" }}>
        <Group gap="sm">
          <Box w={16} h={16} bg={open.length ? "satim.6" : "green.6"} style={{ borderRadius: 16 }} />
          <Text fz={24} fw={700}>
            {fr.ui.wall.status} : {open.length ? fr.ui.wall.watch(open.length) : fr.ui.wall.ok}
          </Text>
        </Group>
      </Card>

      <Grid gutter="md">
        <Grid.Col span={{ base: 12, lg: 3 }}>
          <Stack gap="md">
            <Card>
              <Text c="dimmed" fw={600} tt="uppercase" size="sm">
                {fr.ui.kpi.observed}
              </Text>
              <Text fz={44} fw={800} className="tf-num" lh={1.1}>
                {obs ? tx(obs.value) : fr.common.none}
              </Text>
              <Text c="dimmed">
                {fr.forecast.txPerHour} · {obs ? fmtDateTime(obs.ts) : ""}
              </Text>
              {obs?.ref != null && (
                <Text fw={600} mt={4}>
                  {signedPct(pctChange(obs.value, obs.ref), 1)} {fr.ui.kpi.vsLastWeek}
                </Text>
              )}
            </Card>
            <Card className="tf-kpi-accent">
              <Text c="dimmed" fw={600} tt="uppercase" size="sm">
                {fr.ui.kpi.nextPeak}
              </Text>
              {next ? (
                <>
                  <Text fz={30} fw={800} className="tf-num" lh={1.15}>
                    {fmtDateTime(next.start)}
                  </Text>
                  <Text fz={28} fw={800} c="satim.7">
                    {signedPct(next.pct_vs_normal)}
                  </Text>
                  <Text c="dimmed">
                    {isCentral ? `${next.bank_id} · ` : ""}
                    {next.channel ? label("channelsShort", next.channel) : fr.alert.bankTotal}
                    {peakVolume(next) != null && ` · ${tx(peakVolume(next))} ${fr.forecast.txPerHour}`}
                  </Text>
                  {linkedIds(next).length > 0 && (
                    <Text>{linkedIds(next).map((id) => byId[id]?.title ?? id).join(", ")}</Text>
                  )}
                </>
              ) : (
                <Text fz={22} fw={700} c="green.7">
                  {fr.ui.kpi.noPeak}
                </Text>
              )}
            </Card>
          </Stack>
        </Grid.Col>
        <Grid.Col span={{ base: 12, lg: 9 }}>
          <Card h="100%">
            <Text fw={700} fz="lg" mb="xs">
              {fr.ui.chart.title}
            </Text>
            {forecast && <ForecastChart history={history} forecast={forecast} events={[]} hours={168} height={360} />}
          </Card>
        </Grid.Col>
        <Grid.Col span={{ base: 12, lg: 6 }}>
          <Card h="100%">
            <Text fw={700} fz="lg" mb="xs">
              {fr.ui.alertsPanel.title}
            </Text>
            {open.length === 0 ? (
              <Text c="dimmed">{fr.ui.alertsPanel.empty}</Text>
            ) : (
              open.slice(0, 4).map((a) => <AlertItem key={a.alert_id} alert={a} showBank={isCentral} link={false} />)
            )}
          </Card>
        </Grid.Col>
        <Grid.Col span={{ base: 12, lg: 6 }}>
          <Card h="100%">
            <Text fw={700} fz="lg" mb="xs">
              {fr.ui.events.title}
            </Text>
            {upcoming.length === 0 ? (
              <Text c="dimmed">{fr.ui.events.empty}</Text>
            ) : (
              <Stack gap={6}>
                {upcoming.slice(0, 5).map((e) => (
                  <Group key={e.event_id} justify="space-between" wrap="nowrap">
                    <Text fw={600} lineClamp={1} style={{ flex: 1, minWidth: 0 }}>
                      {e.title}
                    </Text>
                    <Group gap={6} wrap="nowrap" style={{ flexShrink: 0 }}>
                      <Text c="dimmed" size="sm" style={{ whiteSpace: "nowrap" }}>
                        {fmtPeriod(e.start, e.end)}
                      </Text>
                      <Badge color={colors.eventStatus[e.status] ?? "gray"} variant="light">
                        {label("eventStatus", e.status)}
                      </Badge>
                    </Group>
                  </Group>
                ))}
              </Stack>
            )}
          </Card>
        </Grid.Col>
      </Grid>
      <Text size="xs" c="dimmed" mt="sm">
        {fr.ui.wall.refresh} · {fr.forecast.disclaimer}
      </Text>
    </Box>
  );
}
