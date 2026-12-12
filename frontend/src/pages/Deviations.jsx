// Pics inexpliqués: last week's reality vs the forecast made 7 days ago, per bank x channel (GET /deviations).
// The platform only points out the gap; a person decides: "Déclarer la cause" opens the declare form pre-filled
// (the normal POST /events and its validation rules), "Ignorer" needs a comment and is audited.
// Scope comes from the server (bank roles: own bank; central admin: all banks + per-bank counts).
import { useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import {
  Alert, Badge, Button, Card, Center, Group, Loader, Modal, SegmentedControl, SimpleGrid, Stack, Text, Textarea,
} from "@mantine/core";
import { api } from "../api/client.js";
import { useAuth } from "../auth/AuthContext.jsx";
import EmptyState from "../components/EmptyState.jsx";
import Icon from "../components/Icon.jsx";
import PageHeader from "../components/PageHeader.jsx";
import { fmtDateTime, fmtPeriod, fr, label, num } from "../i18n/fr.js";
import { modelName } from "../utils/ops.js";
import { addHours } from "../utils/time.js";

const t = fr.deviations;
const STATUSES = ["a_traiter", "explique", "ignore"];
const STATUS_COLOR = { a_traiter: "orange", explique: "gray", ignore: "gray" };
const dec = (x) => String(x).replace(".", ",");

function DeviationCard({ d, canDeclare, onDeclare, onDismiss, highlighted }) {
  const up = d.direction === "hausse";
  return (
    <Card id={d.deviation_id} withBorder radius="md" padding="md"
          style={highlighted ? { borderColor: "var(--mantine-color-orange-6)" } : undefined}>
      <Group justify="space-between" wrap="nowrap" gap="xs" mb={6}>
        <Group gap={8} wrap="nowrap">
          <Badge color={up ? "satim" : "blue"} variant="light">{t.direction[d.direction]}</Badge>
          <Text fw={700} size="sm">{d.bank_id} · {label("channelsShort", d.channel)}</Text>
        </Group>
        <Badge color={STATUS_COLOR[d.status]} variant={d.status === "a_traiter" ? "filled" : "light"}>
          {t.status[d.status]}
        </Badge>
      </Group>
      <Text size="sm">{fmtPeriod(d.start, addHours(d.end, 1))} · {t.hours(d.hours)}</Text>

      <Group gap="lg" mt="sm" wrap="wrap">
        <div>
          <Text size="xs" c="dimmed">{t.observed} ({d.peak_ts.slice(11, 16)})</Text>
          <Text fw={750} className="tf-num" c={up ? "satim.7" : "blue.7"}>{num(Math.round(d.observed))} tx</Text>
        </div>
        <div>
          <Text size="xs" c="dimmed">{t.forecast}</Text>
          <Text fw={600} className="tf-num">{num(Math.round(d.yhat))} tx</Text>
        </div>
        <div>
          <Text size="xs" c="dimmed">{t.range}</Text>
          <Text size="sm" className="tf-num">{num(Math.round(d.lo))} – {num(Math.round(d.hi))}</Text>
        </div>
      </Group>
      <Text size="xs" c="dimmed" mt={4}>
        {d.ratio != null && `${t.ratio(dec(d.ratio))} · `}{t.gap(num(Math.round(d.gap_volume)))}
      </Text>

      {d.linked_events.length > 0 && (
        <Stack gap={2} mt="sm">
          <Text size="xs" c="dimmed">{t.linked}</Text>
          {d.linked_events.map((e) => (
            <Text key={e.event_id} size="xs">
              {e.event_id} · {e.title} ({label("eventStatus", e.status)})
            </Text>
          ))}
        </Stack>
      )}
      {d.review && (
        <Text size="xs" c="dimmed" mt="sm">
          {t.reviewed(d.review.actor_user_id, fmtDateTime(d.review.reviewed_at))} : « {d.review.comment} »
        </Text>
      )}

      {d.status === "a_traiter" && (
        <Group gap="xs" mt="md">
          {canDeclare && (
            <Button size="compact-sm" leftSection={<Icon name="plus" size={14} />} onClick={() => onDeclare(d)}>
              {t.declare}
            </Button>
          )}
          <Button size="compact-sm" variant="default" onClick={() => onDismiss(d)}>{t.dismiss}</Button>
        </Group>
      )}
    </Card>
  );
}

export default function Deviations() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const highlight = params.get("deviation");
  const isCentral = user.role === "central_admin";
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [tab, setTab] = useState("a_traiter");
  const [bank, setBank] = useState(null);
  const [dismissing, setDismissing] = useState(null);
  const [comment, setComment] = useState("");
  const [saving, setSaving] = useState(false);
  const [dismissError, setDismissError] = useState(null);

  useEffect(() => {
    api.getDeviations().then(setData).catch((err) => setError(err.message));
  }, []);

  useEffect(() => {
    const item = data?.items.find((d) => d.deviation_id === highlight);
    if (!item) return;
    setTab(item.status);
    if (isCentral) setBank(item.bank_id);
  }, [data, highlight, isCentral]);

  const totals = useMemo(() => {
    const c = { a_traiter: 0, explique: 0, ignore: 0 };
    (data?.items ?? []).forEach((d) => { if (!bank || d.bank_id === bank) c[d.status] += 1; });
    return c;
  }, [data, bank]);
  const shown = (data?.items ?? []).filter((d) => d.status === tab && (!bank || d.bank_id === bank));

  useEffect(() => {
    if (highlight) document.getElementById(highlight)?.scrollIntoView({ block: "nearest" });
  }, [data, highlight, tab, bank]);

  const declare = (d) => {
    const p = new URLSearchParams({
      from: d.deviation_id,
      start: d.start.slice(0, 16),
      end: addHours(d.end, 1).slice(0, 16),
      channels: d.channel,
      title: t.declareTitle(label("channelsShort", d.channel), fmtDateTime(d.start).slice(0, 10)),
      description: t.declareDescription(t.direction[d.direction], num(Math.round(d.observed)), num(Math.round(d.yhat)), d.deviation_id),
    });
    navigate(`/declare?${p}`);
  };

  const confirmDismiss = () => {
    setSaving(true);
    setDismissError(null);
    api
      .dismissDeviation(dismissing.deviation_id, comment.trim())
      .then((updated) => {
        setData((cur) => ({ ...cur, items: cur.items.map((d) => (d.deviation_id === updated.deviation_id ? updated : d)) }));
        setDismissing(null);
        setComment("");
      })
      .catch((err) => setDismissError(err.message))
      .finally(() => setSaving(false));
  };

  return (
    <Stack gap="md">
      <PageHeader title={fr.nav.deviations} subtitle={t.subtitle} />
      {error && <Alert color="red">{error}</Alert>}
      {!data && !error && <Center py="xl"><Loader /></Center>}

      {data && (
        <>
          <Card withBorder radius="md" padding="sm" className="tf-advisor">
            <Group justify="space-between" wrap="wrap" gap="xs">
              <Text size="sm">{t.window(fmtDateTime(data.window_start), fmtDateTime(data.window_end))}</Text>
              <Badge variant="light" color="satim">{t.badge}</Badge>
            </Group>
            <Text size="xs" c="dimmed" mt={4}>
              {t.rule(dec(data.spike_factor), dec(data.drop_factor), num(data.min_volume))} {data.note}
            </Text>
            <Text size="xs" c="dimmed" mt={2}>{t.model(modelName(data.model, data._mock))}</Text>
          </Card>

          {isCentral && (
            <Group gap="xs" wrap="wrap">
              <Text size="xs" fw={700} c="dimmed" tt="uppercase">{t.perBank}</Text>
              {Object.entries(data.counts).map(([b, c]) => (
                <Button key={b} size="compact-sm" variant={bank === b ? "filled" : "light"} color={c.a_traiter ? "orange" : "gray"}
                        onClick={() => setBank(bank === b ? null : b)}>
                  {b} · {c.a_traiter} {t.status.a_traiter.toLowerCase()}
                </Button>
              ))}
            </Group>
          )}

          <SegmentedControl value={tab} onChange={setTab} w="fit-content"
                            data={STATUSES.map((s) => ({ value: s, label: `${t.status[s]} (${totals[s]})` }))} />

          {shown.length === 0 ? (
            <EmptyState icon="check" tone="ok" text={t.empty[tab]} />
          ) : (
            <SimpleGrid type="container" cols={{ base: 1, "820px": 2, "1240px": 3 }} spacing="sm">
              {shown.map((d) => (
                <DeviationCard key={d.deviation_id} d={d} canDeclare={!isCentral} onDeclare={declare}
                               highlighted={d.deviation_id === highlight}
                               onDismiss={(x) => { setDismissing(x); setComment(""); setDismissError(null); }} />
              ))}
            </SimpleGrid>
          )}
        </>
      )}

      <Modal opened={Boolean(dismissing)} onClose={() => setDismissing(null)} title={t.dismissTitle} centered>
        {dismissing && (
          <Stack gap="sm">
            <Text size="sm">
              {dismissing.bank_id} · {label("channelsShort", dismissing.channel)} · {fmtPeriod(dismissing.start, addHours(dismissing.end, 1))}
            </Text>
            <Textarea label={t.comment} description={t.dismissHelp} withAsterisk autosize minRows={2}
                      value={comment} onChange={(e) => setComment(e.currentTarget.value)} maxLength={1000}
                      placeholder={t.dismissPlaceholder} />
            {dismissError && <Alert color="red">{dismissError}</Alert>}
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setDismissing(null)}>{fr.common.cancel}</Button>
              <Button onClick={confirmDismiss} loading={saving} disabled={comment.trim().length < 3}>{t.confirm}</Button>
            </Group>
          </Stack>
        )}
      </Modal>
    </Stack>
  );
}
