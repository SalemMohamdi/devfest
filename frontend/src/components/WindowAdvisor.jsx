// WindowAdvisor — "Smart Window Advisor" on the declare form (bank roles, movable events: maintenance, campaigns).
// Asks GET /forecasts/windows for the 3 lowest-risk slots in the bank's +168 h forecast and shows how each one
// compares with the slot typed in the form. "Utiliser ce créneau" only fills the form's dates: the user still
// reviews and submits (no automated decision, CLAUDE.md §7.3). Every figure comes from the API.
import { useEffect, useRef, useState } from "react";
import { Alert, Badge, Button, Card, Group, Loader, SegmentedControl, Stack, Text } from "@mantine/core";
import { api } from "../api/client.js";
import { fmtPeriod, fr, num } from "../i18n/fr.js";
import { modelName, signedPct } from "../utils/ops.js";
import { addHours } from "../utils/time.js";
import Icon from "./Icon.jsx";

// Categories whose date a bank can usually move, with a sensible default length.
export const ADVISOR_DEFAULT_HOURS = {
  maintenance_ou_incident_planifie: 4,
  campagne_de_factures: 48,
  promotion_commercant: 48,
};
const DURATIONS = [2, 4, 6, 8, 12, 24, 48, 72];
const HORIZON_HOURS = 168; // the forecast the advisor scans

const toLocal = (iso) => iso.slice(0, 16); // "…T10:00:00+01:00" -> datetime-local value, no browser time zone
const toIso = (local) => (local ? `${local.slice(0, 16)}:00+01:00` : null);

// Rendered with key={category}: another category starts again with its own default length.
export default function WindowAdvisor({ category, channels, allChannels, start, durationFromForm, onPick }) {
  const [duration, setDuration] = useState(String(durationFromForm || ADVISOR_DEFAULT_HOURS[category] || 4));
  const [advice, setAdvice] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [picked, setPicked] = useState(null);

  const request = useRef(0); // only the latest request may fill the panel

  // The length typed in the form wins, whatever it is (5 h, 30 h...), up to the forecast horizon.
  const fits = (h) => h >= 1 && h <= HORIZON_HOURS;
  useEffect(() => {
    if (fits(durationFromForm)) setDuration(String(durationFromForm));
  }, [durationFromForm]);
  const durations = [...new Set([...DURATIONS, Number(duration)])].sort((a, b) => a - b);

  // Other channels, length or start (unless it is the slot just picked here) make the previous answer stale.
  const clear = () => {
    request.current += 1;
    setAdvice(null);
    setPicked(null);
    setError(null);
    setLoading(false);
  };
  useEffect(clear, [channels.join(","), duration]);
  useEffect(() => {
    if (toIso(start) !== picked) clear();
  }, [start]); // eslint-disable-line react-hooks/exhaustive-deps

  const run = () => {
    const id = ++request.current;
    const mine = (fn) => (value) => id === request.current && fn(value);
    setLoading(true);
    setError(null);
    setPicked(null);
    api
      .getWindowAdvice({
        category,
        channels: (channels.length ? channels : allChannels).join(","), // no channel chosen yet: the whole bank
        duration_hours: Number(duration),
        start: toIso(start) || undefined,
      })
      .then(mine(setAdvice))
      .catch(mine((err) => setError(err.message)))
      .finally(mine(() => setLoading(false)));
  };

  const pick = (w) => {
    const startIso = w.start;
    setPicked(w.start);
    onPick(toLocal(startIso), toLocal(addHours(startIso, advice.duration_hours)));
  };

  const reduction = advice?.mode === "reduction";
  const factor = advice ? String(advice.factor).replace(".", ",") : "";
  const metric = (w) =>
    reduction ? fr.advisor.exposed(num(Math.round(w.volume))) : fr.advisor.projected(String(w.capacity_pct).replace(".", ","));

  return (
    <Card withBorder radius="md" padding="md" className="tf-advisor">
      <Group justify="space-between" wrap="wrap" gap="xs" mb={6}>
        <Group gap={8} wrap="nowrap">
          <Icon name="sparkles" size={18} color="var(--mantine-color-satim-7)" />
          <Text fw={700}>{fr.advisor.title}</Text>
        </Group>
        <Badge variant="light" color="satim">{fr.advisor.badge}</Badge>
      </Group>
      <Text size="sm" c="dimmed" mb="sm">{fr.advisor.intro}</Text>

      <Group gap="sm" align="flex-end" wrap="wrap">
        <div>
          <Text size="xs" fw={600} mb={4}>{fr.advisor.duration}</Text>
          <SegmentedControl size="xs" value={duration} onChange={setDuration}
                            data={durations.map((h) => ({ value: String(h), label: fr.advisor.hours(h) }))} />
        </div>
        <Button onClick={run} loading={loading} variant={advice ? "light" : "filled"}
                leftSection={<Icon name="search" size={15} />}>
          {advice ? fr.advisor.again : fr.advisor.button}
        </Button>
      </Group>
      {!channels.length && <Text size="xs" c="dimmed" mt={6}>{fr.advisor.noChannels}</Text>}
      {durationFromForm > HORIZON_HOURS && <Text size="xs" c="orange.8" mt={6}>{fr.advisor.tooLong}</Text>}
      {error && <Alert color="red" mt="sm">{error}</Alert>}
      {loading && !advice && <Loader size="sm" mt="sm" />}

      {advice && (
        <Stack gap="xs" mt="md">
          <Text size="xs" c="dimmed">
            {reduction ? fr.advisor.criterion.reduction(factor) : fr.advisor.criterion.addition(factor)}
          </Text>

          <Card withBorder radius="sm" padding="xs" bg="var(--mantine-color-gray-0)">
            <Text size="xs" fw={700} tt="uppercase" c="dimmed">{fr.advisor.yours}</Text>
            {advice.requested ? (
              <Group justify="space-between" wrap="wrap" gap={4}>
                <Text size="sm">{fmtPeriod(advice.requested.start, addHours(advice.requested.end, 1))}</Text>
                <Text size="sm" fw={600} className="tf-num">{metric(advice.requested)}</Text>
                <Text size="xs" c="dimmed" w="100%">{fr.advisor.peaks(advice.requested.peak_hours)}</Text>
              </Group>
            ) : (
              <Text size="sm" c="dimmed">{start ? fr.advisor.yoursOutside : fr.advisor.yoursNone}</Text>
            )}
          </Card>

          {!advice.windows.length && <Text size="sm">{fr.advisor.noSlot}</Text>}
          {advice.windows.map((w) => (
            <Card key={w.start} withBorder radius="sm" padding="xs" className="tf-advisor-option"
                  data-picked={picked === w.start || undefined}>
              <Group justify="space-between" wrap="wrap" gap={6}>
                <Group gap={8} wrap="nowrap">
                  <Badge color={w.rank === 1 ? "green" : "gray"} variant={w.rank === 1 ? "filled" : "light"}>
                    {fr.advisor.rank(w.rank)}
                  </Badge>
                  <Text size="sm" fw={600}>{fmtPeriod(w.start, addHours(w.end, 1))}</Text>
                </Group>
                {w.is_requested ? (
                  <Badge color="green" variant="light">{fr.advisor.alreadyBest}</Badge>
                ) : (
                  <Button size="compact-sm" variant={picked === w.start ? "filled" : "light"} onClick={() => pick(w)}
                          leftSection={<Icon name="check" size={14} />}>
                    {fr.advisor.use}
                  </Button>
                )}
              </Group>
              <Group gap="md" mt={4} wrap="wrap">
                <Text size="sm" className="tf-num">{metric(w)}</Text>
                {w.change_pct != null && !w.is_requested && (
                  <Text size="sm" fw={700} c={w.change_pct < 0 ? "green.7" : "orange.7"} className="tf-num">
                    {fr.advisor.vsYours(signedPct(w.change_pct))}
                    {!reduction && w.capacity_points != null && ` · ${fr.advisor.points(signedPct(w.capacity_points).replace(" %", ""))}`}
                  </Text>
                )}
                <Text size="xs" c={w.peak_hours ? "orange.7" : "dimmed"}>{fr.advisor.peaks(w.peak_hours)}</Text>
              </Group>
            </Card>
          ))}

          {picked && <Alert color="green" variant="light" p="xs"><Text size="xs">{fr.advisor.used}</Text></Alert>}
          <Text size="xs" c="dimmed">{fr.advisor.note}</Text>
          <Text size="xs" c="dimmed">{fr.advisor.model(modelName(advice.model, advice._mock))}</Text>
        </Stack>
      )}
    </Card>
  );
}
