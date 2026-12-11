// Calendar (FE-4): central calendar + declared events the user may see (the server filters them, scope.py).
// Colour AND style per status, a legend that explains each status, filters, and a detail drawer with history.
//
// Time zone: FullCalendar would use the browser's local time. We give it the "+01:00" wall-clock time with
// the offset removed and tell it the zone is UTC, so 10:00 Algiers is always drawn at 10:00, on any laptop.
import { useEffect, useMemo, useState } from "react";
import FullCalendar from "@fullcalendar/react";
import dayGridPlugin from "@fullcalendar/daygrid";
import timeGridPlugin from "@fullcalendar/timegrid";
import frLocale from "@fullcalendar/core/locales/fr";
import { useSearchParams } from "react-router-dom";
import {
  Alert, Badge, Card, Group, Loader, SegmentedControl, Select, Stack, Text, Tooltip, useMantineTheme,
} from "@mantine/core";
import { api } from "../api/client.js";
import { useAuth } from "../auth/AuthContext.jsx";
import EventDetail from "../components/EventDetail.jsx";
import { colors, fr, label } from "../i18n/fr.js";
import { addDays } from "../utils/time.js";
import "./Calendar.css";
import PageHeader from "../components/PageHeader.jsx";

const STATUSES = ["confirme", "estime", "propose", "en_attente", "approuve", "rejete"];
const CHANNELS = ["TPE", "GAB", "ECOMMERCE", "MOBILE", "GUICHET"];
const EMPTY_FILTERS = { source: null, category: null, channel: null, status: null, bank_id: null };

const naive = (iso) => iso.slice(0, 19); // "2026-11-05T10:00:00+01:00" -> "2026-11-05T10:00:00" (read as UTC)
const toAlgiers = (fcStr) => `${fcStr.slice(0, 10)}T00:00:00+01:00`; // FullCalendar range -> API timestamp
const opts = (codes, group) => codes.map((c) => ({ value: c, label: label(group, c) }));

export default function CalendarPage() {
  const { user } = useAuth();
  const theme = useMantineTheme();
  const isCentral = user.role === "central_admin";
  const [params] = useSearchParams();
  const linkedEventId = params.get("event");

  const [meta, setMeta] = useState(null);
  const [banks, setBanks] = useState([]);
  const [range, setRange] = useState(null); // {start, end} in +01:00
  const [filters, setFilters] = useState(EMPTY_FILTERS);
  const [events, setEvents] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [openId, setOpenId] = useState(null);
  const [linkedEventResult, setLinkedEventResult] = useState(null);
  const resolvedLink = linkedEventResult?.id === linkedEventId ? linkedEventResult : null;
  const highlightedEvent = resolvedLink?.event;

  useEffect(() => {
    Promise.all([api.getMeta(), isCentral ? api.getBanks() : Promise.resolve([])])
      .then(([m, b]) => {
        setMeta(m);
        setBanks(b);
      })
      .catch((err) => setError(err.message));
  }, [isCentral]);

  useEffect(() => {
    setOpenId(null);
    if (!linkedEventId) return;
    let cancelled = false;
    setFilters(EMPTY_FILTERS);
    api.getEvent(linkedEventId)
      .then((event) => {
        if (cancelled) return;
        setLinkedEventResult({ id: linkedEventId, event: event.event_id === linkedEventId ? event : null });
      })
      .catch(() => !cancelled && setLinkedEventResult({ id: linkedEventId, event: null }));
    return () => {
      cancelled = true;
    };
  }, [linkedEventId]);

  useEffect(() => {
    if (!range) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    api
      .getEvents({ ...range, ...filters })
      .then((list) => !cancelled && setEvents(list))
      .catch((err) => !cancelled && setError(err.message))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [range, filters]);

  const categoryName = useMemo(() => {
    const map = Object.fromEntries((meta?.categories ?? []).map((c) => [c.code, c.label_fr]));
    return (code) => map[code] ?? code;
  }, [meta]);

  const fcEvents = useMemo(
    () =>
      events
        // mock mode ignores query params: apply the same filters here (no effect on real API results)
        .filter((e) => Object.entries(filters).every(([k, v]) => !v || (k === "channel" ? e.channels?.includes(v) : e[k] === v)))
        .map((e) => {
          const c = theme.colors[colors.eventStatus[e.status] ?? "gray"];
          const outline = e.status === "propose" || e.status === "en_attente";
          return {
            id: e.event_id,
            title: e.bank_id ? `${e.title} · ${e.bank_id}` : e.title,
            start: naive(e.start),
            end: naive(e.end),
            backgroundColor: outline ? c[1] : e.status === "rejete" ? c[1] : c[6],
            borderColor: c[7],
            textColor: outline || e.status === "rejete" ? c[9] : "#fff",
            classNames: [
              `ev-${e.status}`,
              e.visibility === "organisation_uniquement" ? "ev-confidentiel" : "",
              e.event_id === highlightedEvent?.event_id ? "ev-highlighted" : "",
            ].filter(Boolean),
          };
        }),
    [events, filters, theme, highlightedEvent],
  );

  const set = (key) => (v) => setFilters((f) => ({ ...f, [key]: v }));

  return (
    <Stack gap="md">
      <Group justify="space-between" align="flex-end">
        <PageHeader title={fr.nav.calendar} />
        {loading && <Loader size="sm" />}
      </Group>

      <Group gap="sm" align="flex-end" wrap="wrap">
        <Select
          label={fr.filters.status}
          w={210}
          clearable
          placeholder={fr.filters.all}
          value={filters.status}
          onChange={set("status")}
          data={opts(STATUSES, "eventStatus")}
        />
        <SegmentedControl
          value={filters.source ?? "all"}
          onChange={(v) => set("source")(v === "all" ? null : v)}
          data={[{ value: "all", label: fr.filters.all }, ...opts(["calendar", "declared"], "source")]}
        />
        <Select
          label={fr.filters.category}
          w={240}
          clearable
          searchable
          placeholder={fr.filters.all}
          value={filters.category}
          onChange={set("category")}
          data={(meta?.categories ?? []).map((c) => ({ value: c.code, label: c.label_fr }))}
        />
        <Select
          label={fr.filters.channel}
          w={170}
          clearable
          placeholder={fr.filters.all}
          value={filters.channel}
          onChange={set("channel")}
          data={opts(CHANNELS, "channelsShort")}
        />
        {isCentral && (
          <Select
            label={fr.filters.bank}
            w={160}
            clearable
            placeholder={fr.filters.all}
            value={filters.bank_id}
            onChange={set("bank_id")}
            data={banks.map((b) => b.bank_id)}
          />
        )}
      </Group>

      {/* Legend: colour + style + plain-words meaning of each status */}
      <Group gap="xs">
        {STATUSES.map((s) => (
          <Tooltip key={s} label={fr.eventStatusHelp[s]} multiline w={280}>
            <Badge
              color={colors.eventStatus[s]}
              variant={s === "propose" || s === "en_attente" ? "outline" : s === "rejete" ? "light" : "filled"}
              style={{
                borderStyle: s === "propose" ? "dashed" : undefined,
                textDecoration: s === "rejete" ? "line-through" : undefined,
                cursor: "help",
              }}
            >
              {label("eventStatus", s)}
            </Badge>
          </Tooltip>
        ))}
        <Badge variant="filled" color="dark">
          🔒 {fr.confidential}
        </Badge>
      </Group>

      {error && <Alert color="red">{error}</Alert>}
      {resolvedLink && !highlightedEvent && <Alert color="yellow">{fr.ui.events.unavailable}</Alert>}
      {highlightedEvent && fcEvents.some((event) => event.id === linkedEventId) && (
        <Alert color="satim" variant="light">{fr.ui.events.openHighlighted}</Alert>
      )}

      <Card withBorder radius="md" padding="sm">
        {meta && (!linkedEventId || resolvedLink) ? (
          <FullCalendar
            key={linkedEventId ?? "calendar"}
            plugins={[dayGridPlugin, timeGridPlugin]}
            locale={frLocale}
            timeZone="UTC"
            now={naive(meta.as_of)}
            initialDate={naive(highlightedEvent?.start ?? addDays(meta.as_of, 1))}
            initialView="dayGridMonth"
            headerToolbar={{ left: "prev,next today", center: "title", right: "dayGridMonth,timeGridWeek" }}
            height="auto"
            dayMaxEvents={highlightedEvent ? false : 4}
            eventDisplay="block"
            eventInteractive
            nowIndicator
            events={fcEvents}
            datesSet={(info) => setRange({ start: toAlgiers(info.startStr), end: toAlgiers(info.endStr) })}
            eventClick={(info) => setOpenId(info.event.id)}
            eventDidMount={(info) => {
              const e = events.find((x) => x.event_id === info.event.id);
              if (e) info.el.title = `${label("eventStatus", e.status)} · ${categoryName(e.category)}`;
              if (info.event.id === highlightedEvent?.event_id && info.isStart) {
                requestAnimationFrame(() => {
                  if (!info.el.isConnected) return;
                  info.el.scrollIntoView({ block: "nearest" });
                  info.el.focus({ preventScroll: true });
                });
              }
            }}
          />
        ) : (
          <Loader m="xl" />
        )}
      </Card>

      <Text size="xs" c="dimmed">
        {fr.impactHelp}
      </Text>

      <EventDetail eventId={openId} onClose={() => setOpenId(null)} categories={meta?.categories ?? []}
                   preferredAlertId={openId === linkedEventId ? params.get("alert") : null} />
    </Stack>
  );
}
