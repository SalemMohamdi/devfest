// DeclareEvent (FE-5): declare an event that may change payment volumes.
//   - bank user / bank admin: a DECLARED event for their own bank (bank_id is added by the server, never sent)
//   - central admin: a CALENDAR event, with its status (confirmé / estimé / proposé) and confidence
// The client never picks the final status: the server applies the validation rules (services/validation.py)
// and we show what it decided ("Votre événement est en attente de validation…").
// Dates: native datetime-local gives "2026-11-05T10:00" (no time zone); we add ":00+01:00" ourselves.
//
// Layout: numbered sections on the left, a live summary on the right (sticky on wide screens).
import { useEffect, useMemo, useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import {
  Alert, Badge, Button, Card, Chip, Grid, Group, Radio, Select, Slider, Stack, Text, Textarea, TextInput,
  ThemeIcon,
} from "@mantine/core";
import { api } from "../api/client.js";
import { useAuth } from "../auth/AuthContext.jsx";
import { colors, fmtPeriod, fr, label } from "../i18n/fr.js";
import Icon from "../components/Icon.jsx";
import PageHeader from "../components/PageHeader.jsx";
import WindowAdvisor, { ADVISOR_DEFAULT_HOURS } from "../components/WindowAdvisor.jsx";

const CHANNELS = ["TPE", "GAB", "ECOMMERCE", "MOBILE", "GUICHET"];
const IMPACTS = ["faible", "moyen", "eleve"];
const VISIBILITIES = ["soumis_validation", "publie_immediatement", "organisation_uniquement"];
const CALENDAR_STATUSES = ["confirme", "estime", "propose"];
const IMPACT_COLOR = { faible: "gray", moyen: "orange", eleve: "satim" };
// /meta has no "source" per category: the 7 bank categories are the ones mapped to the declared-uplift table.
const isDeclaredCategory = (c) => c.effect_group === "declared_uplift";

const EMPTY = {
  title: "",
  category: null,
  start: "",
  end: "",
  scope: "national",
  channels: [],
  impact: "moyen",
  description: "",
  source_comment: "",
  visibility: "soumis_validation",
  status: "confirme",
  confidence: 1,
};

const toIso = (local) => (local ? `${local.slice(0, 16)}:00+01:00` : ""); // "2026-11-05T10:00" -> "...+01:00"

/** Duration between two datetime-local values, in whole hours (both read as +01:00, never the browser's zone). */
function durationHours(start, end) {
  if (!start || !end) return null;
  const ms = Date.parse(toIso(end)) - Date.parse(toIso(start));
  return ms > 0 ? Math.round(ms / 3_600_000) : null;
}

/** The French result sentence for what the server decided. */
function resultMessage(event) {
  if (event.status === "en_attente") return { color: "orange", text: fr.eventForm.resultPending };
  if (event.visibility === "organisation_uniquement") return { color: "teal", text: fr.eventForm.resultOrgOnly };
  if (event.status === "propose") return { color: "gray", text: fr.eventStatusHelp.propose };
  return { color: "green", text: fr.eventForm.resultPublished };
}

/** One numbered block of the form. */
function Section({ n, title, hint, children }) {
  return (
    <Card withBorder radius="lg" padding="lg" className="tf-form-section">
      <Group gap="sm" mb="md" wrap="nowrap" align="flex-start">
        <span className="tf-step-num">{n}</span>
        <div>
          <Text fw={700}>{title}</Text>
          {hint && <Text size="xs" c="dimmed">{hint}</Text>}
        </div>
      </Group>
      <Stack gap="md">{children}</Stack>
    </Card>
  );
}

export default function DeclareEvent() {
  const { user } = useAuth();
  const isCentral = user.role === "central_admin";
  const [categories, setCategories] = useState([]);
  const { state } = useLocation();
  const [assistantDraft, setAssistantDraft] = useState(state?.assistantDraft);
  const [form, setForm] = useState(() => {
    if (!assistantDraft) return EMPTY;
    const { title, category, start, end, channels, impact, description, status } = assistantDraft;
    return {
      ...EMPTY, title, category, channels, description, impact: impact ?? "",
      start: start?.slice(0, 16) ?? "", end: end?.slice(0, 16) ?? "",
      status: status ?? EMPTY.status, confidence: assistantDraft.status ? null : EMPTY.confidence,
    };
  });
  const [errors, setErrors] = useState({});
  const [saving, setSaving] = useState(false);
  const [apiError, setApiError] = useState(null);
  const [created, setCreated] = useState(null);
  // Opened from "Pics inexpliqués" (?from=DEV_…): dates, channel, title and description are pre-filled once.
  const [params] = useSearchParams();
  const fromDeviation = params.get("from");
  useEffect(() => {
    if (!fromDeviation) return;
    setForm((f) => ({
      ...f,
      title: params.get("title") ?? f.title,
      description: params.get("description") ?? f.description,
      start: params.get("start") ?? f.start,
      end: params.get("end") ?? f.end,
      channels: (params.get("channels") ?? "").split(",").filter((c) => CHANNELS.includes(c)),
    }));
  }, [fromDeviation]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    api
      .getMeta()
      .then((m) => setCategories(m.categories ?? []))
      .catch((err) => setApiError(err.message));
  }, []);

  const categoryOptions = useMemo(
    () =>
      categories
        .filter((c) => (isCentral ? !isDeclaredCategory(c) : isDeclaredCategory(c)))
        .map((c) => ({ value: c.code, label: c.label_fr })),
    [categories, isCentral],
  );
  const categoryLabel = categoryOptions.find((c) => c.value === form.category)?.label;

  const set = (key) => (value) => {
    setForm((f) => ({ ...f, [key]: value }));
    setErrors((e) => ({ ...e, [key]: undefined }));
  };
  const setText = (key) => (e) => set(key)(e.currentTarget.value);
  const allChannels = form.channels.length === CHANNELS.length;

  const hours = durationHours(form.start, form.end);
  const checks = [
    { ok: form.title.trim().length >= 3, text: fr.eventForm.fields.title },
    { ok: Boolean(form.category), text: fr.eventForm.fields.category },
    { ok: Boolean(form.start && form.end && hours), text: fr.eventForm.period },
    { ok: form.channels.length > 0, text: fr.eventForm.fields.channels },
    { ok: IMPACTS.includes(form.impact), text: fr.eventForm.fields.impact },
    ...(isCentral && form.status === "estime"
      ? [{ ok: form.confidence != null, text: fr.eventForm.fields.confidence }]
      : []),
  ];
  const ready = checks.every((c) => c.ok);

  const validate = () => {
    const req = fr.eventForm.errorRequired;
    const e = {};
    if (form.title.trim().length < 3) e.title = req;
    if (!form.category) e.category = req;
    if (!form.start) e.start = req;
    if (!form.end) e.end = req;
    if (form.start && form.end && toIso(form.end) <= toIso(form.start)) e.end = fr.eventForm.errorEndBeforeStart;
    if (!form.channels.length) e.channels = req;
    if (!IMPACTS.includes(form.impact)) e.impact = req;
    if (isCentral && form.status === "estime" && form.confidence == null) e.confidence = req;
    setErrors(e);
    return Object.keys(e).length === 0;
  };

  const submit = async (ev) => {
    ev.preventDefault();
    setApiError(null);
    if (!validate()) return;
    const body = {
      title: form.title.trim(),
      category: form.category,
      start: toIso(form.start),
      end: toIso(form.end),
      scope: form.scope.trim() || "national",
      channels: form.channels,
      impact: form.impact,
      description: form.description.trim(),
      source_comment: form.source_comment.trim(),
      ...(assistantDraft ? { assistant_draft: true } : {}),
      ...(isCentral
        ? { status: form.status, confidence: form.status === "estime" ? form.confidence : null }
        : { visibility: form.visibility }),
    };
    setSaving(true);
    try {
      setCreated(await api.createEvent(body));
    } catch (err) {
      setApiError(err.message);
    } finally {
      setSaving(false);
    }
  };

  // ---------- after submit: what the server decided ----------
  if (created) {
    const msg = resultMessage(created);
    const pending = created.status === "en_attente";
    return (
      <Stack gap="md" maw={760}>
        <PageHeader title={fr.eventForm.title} />
        <Card withBorder radius="lg" padding="xl" className="tf-declare-done">
          <Stack gap="md">
            <Group gap="md" wrap="nowrap" align="flex-start">
              <ThemeIcon size={48} radius="xl" color={msg.color} variant="light">
                <Icon name={pending ? "clock" : "check"} size={26} />
              </ThemeIcon>
              <div>
                <Text fw={750} fz="lg">{msg.text}</Text>
                <Text size="sm" c="dimmed" mt={2}>{fr.eventForm.serverDecided}</Text>
              </div>
            </Group>

            <Card withBorder radius="md" padding="md" bg="var(--tf-page)">
              <Stack gap={6}>
                <Group gap="xs">
                  <Badge color={colors.eventStatus[created.status] ?? "gray"}>{label("eventStatus", created.status)}</Badge>
                  <Badge variant="outline" color="gray">{label("visibility", created.visibility)}</Badge>
                  <Text size="xs" c="dimmed" className="tf-num">{created.event_id}</Text>
                </Group>
                <Text fw={650}>{created.title}</Text>
                <Text size="sm">{fmtPeriod(created.start, created.end)}</Text>
                {created.rule_applied && <Text size="sm" c="dimmed">{created.rule_applied}</Text>}
              </Stack>
            </Card>

            <div>
              <Text size="sm" fw={650} mb={6}>{fr.eventForm.nextTitle}</Text>
              <Stack gap={4}>
                {(pending ? fr.eventForm.nextPending : fr.eventForm.nextPublished).map((step) => (
                  <Group key={step} gap="xs" wrap="nowrap" align="flex-start">
                    <Icon name="check" size={16} color="var(--mantine-color-gray-5)" />
                    <Text size="sm" c="dimmed">{step}</Text>
                  </Group>
                ))}
              </Stack>
            </div>

            <Group>
              <Button component={Link}
                      to={`/calendar?focus=${encodeURIComponent(created.event_id)}&date=${encodeURIComponent(created.start)}`}
                      leftSection={<Icon name="calendar" size={16} />}>
                {fr.eventForm.seeInCalendar}
              </Button>
              <Button variant="light" leftSection={<Icon name="plus" size={16} />}
                      onClick={() => { setCreated(null); setForm(EMPTY); setErrors({}); setAssistantDraft(null); }}>
                {fr.eventForm.declareAnother}
              </Button>
            </Group>
          </Stack>
        </Card>
      </Stack>
    );
  }

  // ---------- the form ----------
  return (
    <Stack gap="md">
      <PageHeader title={fr.eventForm.title} subtitle={isCentral ? fr.eventForm.subtitleCentral : fr.eventForm.subtitleBank} />
      {apiError && <Alert color="red">{apiError}</Alert>}
      {fromDeviation && !created && (
        <Alert color="satim" variant="light" icon={<Icon name="info" size={16} />}>{fr.deviations.prefilled}</Alert>
      )}
      {assistantDraft && (
        <Alert color="satim" variant="light" icon={<Icon name="sparkles" size={16} />}>
          {fr.assistant.reviewNotice}
          {assistantDraft.date_status === "estime" && ` ${fr.assistant.estimatedNotice}`}
        </Alert>
      )}

      <Grid gutter="lg">
        <Grid.Col span={{ base: 12, lg: 8 }}>
          <form id="declare-form" onSubmit={submit} noValidate>
            <Stack gap="md">
              <Section n={1} title={fr.eventForm.sections.what} hint={fr.eventForm.sections.whatHint}>
                <TextInput label={fr.eventForm.fields.title} withAsterisk value={form.title} onChange={setText("title")}
                           error={errors.title} maxLength={200} placeholder={fr.eventForm.placeholders.title} />
                <Select label={fr.eventForm.fields.category} withAsterisk searchable data={categoryOptions}
                        value={form.category} onChange={set("category")} error={errors.category}
                        placeholder={fr.eventForm.placeholders.category} nothingFoundMessage={fr.common.noResult} />
                <Textarea label={fr.eventForm.fields.description} autosize minRows={2} maxRows={6}
                          value={form.description} onChange={setText("description")} maxLength={2000}
                          placeholder={fr.eventForm.placeholders.description} />
              </Section>

              <Section n={2} title={fr.eventForm.sections.when} hint={fr.eventForm.sections.whenHint}>
                <Group grow align="flex-start">
                  <TextInput type="datetime-local" label={fr.eventForm.fields.start} withAsterisk value={form.start}
                             onChange={setText("start")} error={errors.start} />
                  <TextInput type="datetime-local" label={fr.eventForm.fields.end} withAsterisk value={form.end}
                             onChange={setText("end")} error={errors.end} />
                </Group>
                {hours && <Text size="xs" c="dimmed" mt={-8}>{fr.eventForm.duration(hours)}</Text>}

                <div>
                  <Group justify="space-between" mb={6}>
                    <Text size="sm" fw={500}>
                      {fr.eventForm.fields.channels} <Text span c="red">*</Text>
                    </Text>
                    <Button variant="subtle" size="compact-xs"
                            onClick={() => set("channels")(allChannels ? [] : CHANNELS)}>
                      {allChannels ? fr.eventForm.clearChannels : fr.eventForm.allChannels}
                    </Button>
                  </Group>
                  <Chip.Group multiple value={form.channels} onChange={set("channels")}>
                    <Group gap="xs">
                      {CHANNELS.map((c) => (
                        <Chip key={c} value={c} color="satim" variant="outline" radius="md">
                          {label("channels", c)}
                        </Chip>
                      ))}
                    </Group>
                  </Chip.Group>
                  {errors.channels && <Text size="xs" c="red" mt={4}>{errors.channels}</Text>}
                </div>

                <TextInput label={fr.eventForm.fields.scope} value={form.scope} onChange={setText("scope")} maxLength={120}
                           description={fr.eventForm.scopeHelp} />

                {/* Smart Window Advisor: movable bank events only (maintenance, campaigns). Suggests, never decides. */}
                {!isCentral && ADVISOR_DEFAULT_HOURS[form.category] && (
                  <WindowAdvisor key={form.category} category={form.category} channels={form.channels} allChannels={CHANNELS}
                                 start={form.start} durationFromForm={hours}
                                 onPick={(start, end) => setForm((f) => ({ ...f, start, end }))} />
                )}
              </Section>

              <Section n={3} title={fr.eventForm.sections.impact} hint={fr.impactHelp}>
                <Radio.Group value={form.impact} onChange={set("impact")} aria-label={fr.eventForm.fields.impact}>
                  <Grid gutter="sm">
                    {IMPACTS.map((i) => (
                      <Grid.Col key={i} span={{ base: 12, sm: 4 }}>
                        <Radio.Card value={i} radius="md" className="tf-choice" data-tone={IMPACT_COLOR[i]}>
                          <Group gap="sm" wrap="nowrap" align="flex-start">
                            <Radio.Indicator color="satim" />
                            <div>
                              <Text fw={650} size="sm">{label("impact", i)}</Text>
                              <Text size="xs" c="dimmed">{fr.eventForm.impactShort[i]}</Text>
                            </div>
                          </Group>
                        </Radio.Card>
                      </Grid.Col>
                    ))}
                  </Grid>
                </Radio.Group>
                {errors.impact && <Text size="xs" c="red">{errors.impact}</Text>}
              </Section>

              <Section n={4} title={isCentral ? fr.eventForm.sections.status : fr.eventForm.sections.share}
                       hint={isCentral ? fr.eventForm.sections.statusHint : fr.eventForm.sections.shareHint}>
                {isCentral ? (
                  <>
                    <Select label={fr.eventForm.fields.status} allowDeselect={false} value={form.status}
                            onChange={set("status")} description={fr.eventStatusHelp[form.status]}
                            data={CALENDAR_STATUSES.map((s) => ({ value: s, label: label("eventStatus", s) }))} />
                    {form.status === "estime" && (
                      <div>
                        <Text size="sm" fw={500}>
                          {form.confidence == null
                            ? fr.assistant.confidenceNeeded
                            : `${fr.eventForm.fields.confidence} · ${Math.round(form.confidence * 100)} %`}
                        </Text>
                        <Slider min={0.1} max={1} step={0.05} value={form.confidence ?? 0.5}
                                onChange={set("confidence")} onChangeEnd={set("confidence")}
                                label={(v) => `${Math.round(v * 100)} %`} mt={6} color="satim" />
                        {errors.confidence && <Text size="xs" c="red">{errors.confidence}</Text>}
                      </div>
                    )}
                  </>
                ) : (
                  <Radio.Group value={form.visibility} onChange={set("visibility")} aria-label={fr.eventForm.fields.visibility}>
                    <Stack gap="sm">
                      {VISIBILITIES.map((v) => (
                        <Radio.Card key={v} value={v} radius="md" className="tf-choice">
                          <Group gap="sm" wrap="nowrap" align="flex-start">
                            <Radio.Indicator color="satim" />
                            <div>
                              <Text fw={650} size="sm">{label("visibility", v)}</Text>
                              <Text size="xs" c="dimmed">{fr.visibilityHelp[v]}</Text>
                            </div>
                          </Group>
                        </Radio.Card>
                      ))}
                    </Stack>
                  </Radio.Group>
                )}
                <TextInput label={fr.eventForm.fields.source_comment} value={form.source_comment}
                           onChange={setText("source_comment")} maxLength={1000}
                           placeholder={fr.eventForm.placeholders.source} />
              </Section>
            </Stack>
          </form>
        </Grid.Col>

        {/* ---------- live summary ---------- */}
        <Grid.Col span={{ base: 12, lg: 4 }}>
          <Card withBorder radius="lg" padding="lg" className="tf-declare-summary">
            <Text size="xs" fw={700} c="dimmed" tt="uppercase" lts=".08em">{fr.eventForm.summary}</Text>
            <Text fw={750} fz="lg" mt={6} c={form.title.trim() ? undefined : "dimmed"} lineClamp={3}>
              {form.title.trim() || fr.eventForm.untitled}
            </Text>
            {categoryLabel && <Text size="sm" c="dimmed">{categoryLabel}</Text>}

            <Stack gap={8} mt="md">
              <Group gap="xs" wrap="nowrap">
                <Icon name="clock" size={16} color="var(--tf-muted)" />
                <Text size="sm">
                  {form.start && form.end && hours ? fmtPeriod(toIso(form.start), toIso(form.end)) : fr.eventForm.noPeriod}
                </Text>
              </Group>
              <Group gap={6}>
                {form.channels.length
                  ? form.channels.map((c) => <Badge key={c} variant="light" color="gray">{label("channelsShort", c)}</Badge>)
                  : <Text size="sm" c="dimmed">{fr.eventForm.noChannel}</Text>}
              </Group>
              <Group gap={6}>
                {form.impact && (
                  <Badge color={IMPACT_COLOR[form.impact]} variant="light">
                    {fr.eventForm.fields.impact} : {label("impact", form.impact)}
                  </Badge>
                )}
                {isCentral
                  ? <Badge color={colors.eventStatus[form.status] ?? "gray"} variant="outline">{label("eventStatus", form.status)}</Badge>
                  : <Badge color="gray" variant="outline">{label("visibility", form.visibility)}</Badge>}
              </Group>
            </Stack>

            <Stack gap={4} mt="lg" className="tf-checklist">
              {checks.map((c) => (
                <Group key={c.text} gap={6} wrap="nowrap" data-ok={c.ok || undefined}>
                  <span className="tf-check-dot" />
                  <Text size="xs" c={c.ok ? undefined : "dimmed"}>{c.text}</Text>
                </Group>
              ))}
            </Stack>

            <Alert variant="light" color="gray" mt="md" p="xs" icon={<Icon name="info" size={16} />}>
              <Text size="xs">{fr.eventForm.serverDecides}</Text>
            </Alert>

            <Button type="submit" form="declare-form" fullWidth mt="md" size="md" loading={saving}
                    disabled={!ready} rightSection={<Icon name="check" size={16} />}>
              {fr.eventForm.submit}
            </Button>
            {!ready && <Text size="xs" c="dimmed" ta="center" mt={6}>{fr.eventForm.completeFirst}</Text>}
          </Card>
        </Grid.Col>
      </Grid>
    </Stack>
  );
}
