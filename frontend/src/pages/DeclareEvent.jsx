// DeclareEvent (FE-5): declare an event that may change payment volumes.
//   - bank user / bank admin: a DECLARED event for their own bank (bank_id is added by the server, never sent)
//   - central admin: a CALENDAR event, with its status (confirmé / estimé / proposé) and confidence
// The client never picks the final status: the server applies the validation rules (services/validation.py)
// and we show what it decided ("Votre événement est en attente de validation…").
// Dates: native datetime-local gives "2026-11-05T10:00" (no time zone); we add ":00+01:00" ourselves.
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  Alert, Badge, Button, Card, Checkbox, Group, Radio, SegmentedControl, Select, Slider, Stack, Text, Textarea,
  TextInput,
} from "@mantine/core";
import { api } from "../api/client.js";
import { useAuth } from "../auth/AuthContext.jsx";
import { colors, fmtPeriod, fr, label } from "../i18n/fr.js";
import PageHeader from "../components/PageHeader.jsx";

const CHANNELS = ["TPE", "GAB", "ECOMMERCE", "MOBILE", "GUICHET"];
const IMPACTS = ["faible", "moyen", "eleve"];
const VISIBILITIES = ["soumis_validation", "publie_immediatement", "organisation_uniquement"];
const CALENDAR_STATUSES = ["confirme", "estime", "propose"];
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

/** The French result sentence for what the server decided. */
function resultMessage(event) {
  if (event.status === "en_attente") return { color: "orange", text: fr.eventForm.resultPending };
  if (event.visibility === "organisation_uniquement") return { color: "teal", text: fr.eventForm.resultOrgOnly };
  if (event.status === "propose") return { color: "gray", text: fr.eventStatusHelp.propose };
  return { color: "green", text: fr.eventForm.resultPublished };
}

export default function DeclareEvent() {
  const { user } = useAuth();
  const isCentral = user.role === "central_admin";
  const [categories, setCategories] = useState([]);
  const [form, setForm] = useState(EMPTY);
  const [errors, setErrors] = useState({});
  const [saving, setSaving] = useState(false);
  const [apiError, setApiError] = useState(null);
  const [created, setCreated] = useState(null);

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

  const set = (key) => (value) => {
    setForm((f) => ({ ...f, [key]: value }));
    setErrors((e) => ({ ...e, [key]: undefined }));
  };
  const setText = (key) => (e) => set(key)(e.currentTarget.value);

  const validate = () => {
    const req = fr.eventForm.errorRequired;
    const e = {};
    if (form.title.trim().length < 3) e.title = req;
    if (!form.category) e.category = req;
    if (!form.start) e.start = req;
    if (!form.end) e.end = req;
    if (form.start && form.end && toIso(form.end) <= toIso(form.start)) e.end = fr.eventForm.errorEndBeforeStart;
    if (!form.channels.length) e.channels = req;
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
    return (
      <Stack gap="md" maw={760}>
        <PageHeader title={fr.eventForm.title} />
        <Alert color={msg.color} title={msg.text}>
          <Stack gap={6}>
            <Group gap="xs">
              <Badge color={colors.eventStatus[created.status] ?? "gray"}>{label("eventStatus", created.status)}</Badge>
              <Badge variant="outline" color="gray">
                {label("visibility", created.visibility)}
              </Badge>
              <Text size="sm" c="dimmed">
                {created.event_id}
              </Text>
            </Group>
            <Text size="sm" fw={600}>
              {created.title}
            </Text>
            <Text size="sm">{fmtPeriod(created.start, created.end)}</Text>
            {created.rule_applied && (
              <Text size="sm" c="dimmed">
                {created.rule_applied}
              </Text>
            )}
          </Stack>
        </Alert>
        <Group>
          <Button component={Link} to="/calendar" variant="light">
            {fr.nav.calendar}
          </Button>
          <Button
            variant="subtle"
            onClick={() => {
              setCreated(null);
              setForm(EMPTY);
            }}
          >
            {fr.eventForm.title}
          </Button>
        </Group>
      </Stack>
    );
  }

  // ---------- the form ----------
  return (
    <Stack gap="md" maw={760}>
      <PageHeader title={fr.eventForm.title} />
      {apiError && <Alert color="red">{apiError}</Alert>}

      <Card withBorder radius="md" padding="lg" component="form" onSubmit={submit} noValidate>
        <Stack gap="md">
          <TextInput
            label={fr.eventForm.fields.title}
            withAsterisk
            value={form.title}
            onChange={setText("title")}
            error={errors.title}
            maxLength={200}
          />

          <Select
            label={fr.eventForm.fields.category}
            withAsterisk
            searchable
            data={categoryOptions}
            value={form.category}
            onChange={set("category")}
            error={errors.category}
          />

          <Group grow align="flex-start">
            <TextInput
              type="datetime-local"
              label={fr.eventForm.fields.start}
              withAsterisk
              value={form.start}
              onChange={setText("start")}
              error={errors.start}
            />
            <TextInput
              type="datetime-local"
              label={fr.eventForm.fields.end}
              withAsterisk
              value={form.end}
              onChange={setText("end")}
              error={errors.end}
            />
          </Group>

          <Checkbox.Group
            label={fr.eventForm.fields.channels}
            withAsterisk
            value={form.channels}
            onChange={set("channels")}
            error={errors.channels}
          >
            <Group mt={6}>
              {CHANNELS.map((c) => (
                <Checkbox key={c} value={c} label={label("channels", c)} />
              ))}
            </Group>
          </Checkbox.Group>

          <div>
            <Text size="sm" fw={500} mb={4}>
              {fr.eventForm.fields.impact}
            </Text>
            <SegmentedControl
              value={form.impact}
              onChange={set("impact")}
              data={IMPACTS.map((i) => ({ value: i, label: label("impact", i) }))}
            />
            <Text size="xs" c="dimmed" mt={4}>
              {fr.impactHelp}
            </Text>
          </div>

          {isCentral ? (
            <>
              <Select
                label={fr.eventForm.fields.status}
                allowDeselect={false}
                value={form.status}
                onChange={set("status")}
                data={CALENDAR_STATUSES.map((s) => ({ value: s, label: label("eventStatus", s) }))}
                description={fr.eventStatusHelp[form.status]}
              />
              {form.status === "estime" && (
                <div>
                  <Text size="sm" fw={500}>
                    {fr.eventForm.fields.confidence} : {Math.round(form.confidence * 100)} %
                  </Text>
                  <Slider
                    min={0.1}
                    max={1}
                    step={0.05}
                    value={form.confidence}
                    onChange={set("confidence")}
                    label={(v) => `${Math.round(v * 100)} %`}
                    mt={6}
                  />
                </div>
              )}
            </>
          ) : (
            <Radio.Group label={fr.eventForm.fields.visibility} value={form.visibility} onChange={set("visibility")}>
              <Stack gap="sm" mt={6}>
                {VISIBILITIES.map((v) => (
                  <Radio
                    key={v}
                    value={v}
                    label={label("visibility", v)}
                    description={fr.visibilityHelp[v]}
                  />
                ))}
              </Stack>
            </Radio.Group>
          )}

          <TextInput label={fr.eventForm.fields.scope} value={form.scope} onChange={setText("scope")} maxLength={120} />
          <Textarea
            label={fr.eventForm.fields.description}
            autosize
            minRows={2}
            value={form.description}
            onChange={setText("description")}
            maxLength={2000}
          />
          <TextInput
            label={fr.eventForm.fields.source_comment}
            value={form.source_comment}
            onChange={setText("source_comment")}
            maxLength={1000}
          />

          <Group justify="flex-end">
            <Button type="submit" loading={saving}>
              {fr.eventForm.submit}
            </Button>
          </Group>
        </Stack>
      </Card>
    </Stack>
  );
}
