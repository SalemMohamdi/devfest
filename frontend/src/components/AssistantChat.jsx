// AssistantChat — the conversation itself: scope, answers, suggested questions, input.
// Used by the floating panel (compact) and by the full page. State: hooks/useAssistant.js.
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  Alert, Badge, Button, Card, Center, Group, Loader, Paper, Select, SimpleGrid, Stack, Text, Textarea, ThemeIcon,
} from "@mantine/core";
import { api } from "../api/client.js";
import { ApprovalComparison } from "./ApprovalPreview.jsx";
import { ForecastExplanation, WatchHours } from "./AssistantForecast.jsx";
import { CalendarComparison } from "./CalendarWhatIf.jsx";
import Icon from "./Icon.jsx";
import { fmtDateTime, fmtPeriod, fr, label } from "../i18n/fr.js";
import { alertPath, calendarEventPath } from "../routes.js";
import { addHours } from "../utils/time.js";
import "./Assistant.css";

const t = fr.assistant;
const promptIcons = {
  peak: "peak", drivers: "chart", alerts: "bell", replay: "activity", draft: "calendar",
  approve: "sparkles", remove: "sparkles", compare: "clock", watch: "gauge",
};

function sourceLink(source) {
  const { type, id, bank_id, channel, as_of, ts, title, start } = source;
  if (type === "event") {
    return [calendarEventPath(id), title ? `${title} · ${fmtDateTime(start)}` : id];
  }
  if (type === "alert") return [alertPath(id), `Alerte ${id}`];
  if (type === "model_metrics") return ["/model", fr.nav.model];
  if (type === "deviation") return [`/deviations?${new URLSearchParams({ deviation: id })}`, fr.nav.deviations];
  if (type === "forecast" || type === "history") {
    const params = new URLSearchParams({ bank: bank_id, channel });
    params.set("as_of", as_of ?? addHours(start, -1));
    if (ts || start) params.set("at", ts ?? start);
    const name = type === "history" ? t.historicalData : fr.forecast.forecast;
    return [`/forecasts?${params}`, `${name} · ${fmtDateTime(ts ?? start ?? as_of)}`];
  }
  return [null, `${t.annotation} · ${id}`];
}

function Sources({ sources }) {
  if (!sources?.length) return null;
  return (
    <Group gap={6} pt="xs" className="tf-assistant-sources">
      <Text size="xs" fw={650} c="dimmed" mr={3}>{t.sources}</Text>
      {sources.map((source) => {
        const [path, title] = sourceLink(source);
        const key = `${source.type}-${source.id}-${source.ts ?? ""}`;
        return path ? (
          <Button key={key} component={Link} to={path} size="compact-xs" variant="default" className="tf-assistant-source">
            {title}
          </Button>
        ) : <Text key={key} size="xs" c="dimmed">{title}</Text>;
      })}
    </Group>
  );
}

function Overlaps({ events }) {
  if (!events?.length) return null;
  return (
    <Alert color="orange" variant="light" title={t.overlap}>
      {events.map((e) => (
        <Text key={e.event_id} size="sm">
          {e.title} · {fmtPeriod(e.start, e.end)} · {e.shared_channels.map((c) => label("channelsShort", c)).join(", ")}
        </Text>
      ))}
    </Alert>
  );
}

function Draft({ draft, warnings }) {
  return (
    <Paper withBorder p="md" className="tf-assistant-detail">
      <Stack gap={8}>
        <Group justify="space-between" gap="xs">
          <Text size="xs" fw={650} c="dimmed">{t.draft}</Text>
          {draft.date_status && <Badge color="orange" variant="light">{label("eventStatus", draft.date_status)}</Badge>}
        </Group>
        <Text fw={650}>{draft.title || t.untitled}</Text>
        {(draft.category_label || draft.impact || draft.channels.length > 0) && (
          <Text size="sm" c="dimmed">
            {[draft.category_label, draft.impact && label("impact", draft.impact),
              ...draft.channels.map((c) => label("channelsShort", c))].filter(Boolean).join(" · ")}
          </Text>
        )}
        {draft.start && draft.end && <Text size="sm">{fmtPeriod(draft.start, draft.end)}</Text>}
        {warnings.map((warning) => <Text key={warning} size="xs" c="dimmed">{warning}</Text>)}
        <Button component={Link} to="/declare" state={{ assistantDraft: draft }} w="fit-content" size="sm"
                rightSection={<Icon name="chevronRight" size={14} />}>
          {t.draftReview}
        </Button>
      </Stack>
    </Paper>
  );
}

function Scenario({ scenario }) {
  const { action, bank_id, start, impact, event } = scenario;
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const approval = action === "approve";
  const comparisonLabel = [
    approval ? fr.validation.preview.approved : fr.whatIf.curve[action],
    impact && `${fr.eventForm.fields.impact.toLowerCase()} ${label("impact", impact).toLowerCase()}`,
  ].filter(Boolean).join(" · ");
  const actionLabel = approval ? fr.validation.preview.title : fr.whatIf.action[action];

  async function compare() {
    setLoading(true);
    setError(null);
    try {
      const data = approval
        ? await api.getApprovalPreview(event.event_id, { impact })
        : await api.getCalendarWhatIf(event.event_id, { action, bank_id, start, impact });
      setResult(data);
    } catch (err) {
      setError([404, 409].includes(err.status) ? t.scenarioError : err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <Paper withBorder p="md" className="tf-assistant-detail">
      <Stack gap="sm">
        <div>
          <Text size="sm" fw={650}>{event.title}</Text>
          <Text size="xs" c="dimmed">{bank_id} · {fmtPeriod(event.start, event.end)}</Text>
          <Text size="sm" mt={4}>
            {actionLabel}
            {impact && ` · ${label("impact", event.impact)} → ${label("impact", impact)}`}
            {action === "move" && start && ` · ${fmtDateTime(start)}`}
          </Text>
        </div>
        {!result && (
          <Group gap="xs">
            <Button onClick={compare} loading={loading} size="sm" leftSection={<Icon name="chart" size={16} />}>
              {fr.whatIf.compare}
            </Button>
            <Text size="xs" c="dimmed">{fr.whatIf.readOnly}</Text>
          </Group>
        )}
        {error && <Alert color="red">{error}</Alert>}
        {result && (approval
          ? <ApprovalComparison event={event} preview={result} comparisonLabel={comparisonLabel} />
          : <CalendarComparison event={event} result={result} action={action} comparisonLabel={comparisonLabel} />)}
      </Stack>
    </Paper>
  );
}

function Reply({ reply, selectEvent, busy }) {
  const explained = reply.hours?.[0]?.lead_hours != null;
  return (
    <Stack gap="sm">
      {explained
        ? <ForecastExplanation reply={reply} />
        : <Text size="sm" className="tf-assistant-answer">{reply.answer}</Text>}
      {reply.hours?.[0]?.threshold != null && <WatchHours hours={reply.hours} />}
      {reply.choices?.map((event) => (
        <Group key={event.event_id} justify="space-between" gap="xs">
          <div>
            <Text size="sm" fw={600}>{event.title}</Text>
            <Text size="xs" c="dimmed">{fmtPeriod(event.start, event.end)}</Text>
          </div>
          <Button variant="default" size="compact-sm" disabled={busy} onClick={() => selectEvent(event.event_id)}>
            {t.chooseEvent}
          </Button>
        </Group>
      ))}
      {reply.draft && <Draft draft={reply.draft} warnings={reply.warnings} />}
      {reply.scenario && <Scenario scenario={reply.scenario} />}
      <Overlaps events={reply.overlaps} />
      <Sources sources={reply.sources} />
    </Stack>
  );
}

export default function AssistantChat({ assistant, compact = false }) {
  const {
    user, bank, setBank, channel, setChannel, config, configError, ready, question, setQuestion, turns, busy, ask,
  } = assistant;
  const latest = useRef(null);
  const started = turns.length > 0;

  useEffect(() => {
    if (turns.length) latest.current?.scrollIntoView({ block: "start" });
  }, [turns]);

  const starters = [
    "peak", "drivers", "alerts", "replay", "draft", user.role === "bank_user" ? "remove" : "approve", "compare", "watch",
  ];
  const size = compact ? "xs" : "sm";

  return (
    <div className="tf-assistant" data-compact={compact || undefined}>
      <Stack gap="md" className="tf-assistant-scroll">
        {configError && <Alert color="red">{configError}</Alert>}
        {!config && !configError && <Center py="xl"><Loader /></Center>}
        {config && !ready && <Alert color="orange" variant="light">{t.unavailable[config.status]}</Alert>}
        {config && (
          <Group gap="sm" align="flex-end" grow={compact}>
            {user.role === "central_admin"
              ? <Select size={size} label={fr.filters.bank} value={bank} onChange={setBank} allowDeselect={false} disabled={busy}
                        data={[{ value: "ALL", label: fr.filters.all },
                          ...config.banks.map((b) => ({ value: b.bank_id, label: b.name }))]} />
              : <div>
                  <Text size={size} fw={500}>{fr.filters.bank}</Text>
                  <Text size={size} c="dimmed" py={compact ? 6 : 8}>{config.banks[0]?.name ?? bank}</Text>
                </div>}
            <Select size={size} label={fr.filters.channel} value={channel} onChange={setChannel} allowDeselect={false} disabled={busy}
                    data={["ALL", ...config.meta.channels].map((c) => ({ value: c, label: label("channels", c) }))} />
            {config.provider && !compact && (
              <Text size="xs" c="dimmed" ml="auto" py={8}>{t.providers[config.provider]} · {config.model}</Text>
            )}
          </Group>
        )}

        {ready && !started && (
          <Card withBorder radius="lg" p={compact ? "sm" : "lg"}>
            <Stack gap="sm">
              <Group gap="xs">
                <ThemeIcon variant="light" size="lg" radius="md"><Icon name="sparkles" size={19} /></ThemeIcon>
                <Text fw={650}>{t.promptTitle}</Text>
              </Group>
              <SimpleGrid type="container" cols={{ base: 1, "340px": 2, "900px": 4 }} spacing="xs">
                {starters.map((id) => (
                  <Button key={id} variant="default" size={size} className="tf-assistant-prompt" onClick={() => ask(t.prompts[id][1])}
                          leftSection={<Icon name={promptIcons[id]} size={16} />}>{t.prompts[id][0]}</Button>
                ))}
              </SimpleGrid>
            </Stack>
          </Card>
        )}
        {turns.map((turn, index) => (
          <Stack gap="xs" key={index} ref={index === turns.length - 1 ? latest : undefined} className="tf-assistant-turn">
            <Paper p="sm" radius="lg" className="tf-assistant-question">
              <Text size="sm" className="tf-assistant-answer">{turn.text}</Text>
            </Paper>
            <Card withBorder radius="lg" p={compact ? "sm" : "md"}>
              {turn.error
                ? <Alert color="red">{turn.error}</Alert>
                : turn.reply
                  ? <Reply reply={turn.reply} busy={busy}
                           selectEvent={(id) => ask(`${turn.text.slice(0, 1950)}\nÉvénement ${id}`)} />
                  : <Group gap="xs" role="status"><Loader size="xs" /><Text size="sm">{t.working}</Text></Group>}
            </Card>
          </Stack>
        ))}
      </Stack>
      {ready && (
        <Paper component="form" withBorder p="sm" radius={compact ? 0 : "lg"} className="tf-assistant-composer"
               onSubmit={(event) => { event.preventDefault(); ask(question); }}>
          {/* Once the conversation has started, the same suggestions stay one click away */}
          {started && (
            <div className="tf-assistant-suggestions" role="group" aria-label={t.suggestions}>
              {starters.map((id) => (
                <Button key={id} variant="default" size="compact-xs" radius="xl" disabled={busy} title={t.prompts[id][1]}
                        leftSection={<Icon name={promptIcons[id]} size={12} />} onClick={() => ask(t.prompts[id][1])}>
                  {t.prompts[id][0]}
                </Button>
              ))}
            </div>
          )}
          <Group gap="sm" align="flex-end" wrap="nowrap">
            <Textarea aria-label={t.question} placeholder={t.placeholder} className="tf-assistant-input" autoFocus={compact}
                      minRows={compact ? 1 : 2} maxRows={5} autosize maxLength={2000} disabled={busy} value={question}
                      onChange={(event) => setQuestion(event.currentTarget.value)}
                      onKeyDown={(event) => {
                        if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                          event.preventDefault();
                          ask(question);
                        }
                      }} />
            <Button type="submit" disabled={!question.trim()} loading={busy}>{t.send}</Button>
          </Group>
          <Text size="xs" c="dimmed" mt={6}>{t.synthetic}</Text>
        </Paper>
      )}
    </div>
  );
}
