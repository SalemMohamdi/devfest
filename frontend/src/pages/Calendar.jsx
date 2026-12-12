// Calendar (FE-4): central calendar + declared events the user may see (the server filters them, scope.py).
// Colour AND style per status, a legend that explains each status, filters, and a detail drawer with history.
//
// Time zone: FullCalendar would use the browser's local time. We give it the "+01:00" wall-clock time with
// the offset removed and tell it the zone is UTC, so 10:00 Algiers is always drawn at 10:00, on any laptop.
//
// Highlight from an alert (AlertDetail "Voir dans le calendrier"): /calendar?alert=ALR_…&date=…&focus=DEC_…
// jumps to and outlines an event. Links can also supply ?event=… and let the calendar resolve its date.
// With from/to instead of an event id, the alert period is shaded.
import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import FullCalendar from "@fullcalendar/react";
import dayGridPlugin from "@fullcalendar/daygrid";
import timeGridPlugin from "@fullcalendar/timegrid";
import frLocale from "@fullcalendar/core/locales/fr";
import {
  Alert, Button, Card, Group, Loader, SegmentedControl, Stack, Text, Tooltip,
} from "@mantine/core";
import { api, calendarWhatIfActions } from "../api/client.js";
import { useAuth } from "../auth/AuthContext.jsx";
import CalendarWhatIf from "../components/CalendarWhatIf.jsx";
import EventDetail from "../components/EventDetail.jsx";
import FilterBar, { FilterField, FilterSelect, countActive } from "../components/FilterBar.jsx";
import Icon from "../components/Icon.jsx";
import { alertPath } from "../routes.js";
import { colors, fmtPeriod, fr, label } from "../i18n/fr.js";
import { addDays, addHours } from "../utils/time.js";
import "./Calendar.css";
import PageHeader from "../components/PageHeader.jsx";

const STATUSES = ["confirme", "estime", "propose", "en_attente", "approuve", "rejete"];
const CHANNELS = ["TPE", "GAB", "ECOMMERCE", "MOBILE", "GUICHET"];
const EMPTY_FILTERS = { source: null, category: null, channel: null, status: null, bank_id: null };

const naive = (iso) => iso.slice(0, 19); // "2026-11-05T10:00:00+01:00" -> "2026-11-05T10:00:00" (read as UTC)
const toAlgiers = (fcStr) => `${fcStr.slice(0, 10)}T00:00:00+01:00`; // FullCalendar range -> API timestamp
// Chip colours for a status, as CSS variables read by Calendar.css (--ev-0 lightest … --ev-9 darkest).
const toneVars = (status) => {
  const c = colors.eventStatus[status] ?? "gray";
  return Object.fromEntries([0, 1, 6, 9].map((i) => [`--ev-${i}`, `var(--mantine-color-${c}-${i})`]));
};

/** One event chip: time (timed events), lock if confidential, title, declaring bank. Same markup in grid and legend. */
function EventChip({ status, title, time, bank, confidential }) {
  return (
    <div className={`tf-ev tf-ev-${status}`} style={toneVars(status)}>
      {time && <span className="tf-ev-time">{time}</span>}
      {confidential && <span className="tf-ev-lock" role="img" aria-label={fr.confidential}>🔒</span>}
      <span className="tf-ev-title">{title}</span>
      {bank && <span className="tf-ev-bank">{bank}</span>}
    </div>
  );
}

const HOUR = 3600 * 1000;
const isMultiDay = (e) => Date.parse(e.end) - Date.parse(e.start) >= 23 * HOUR;
// all-day ends are exclusive: an event ending on 05/11 at 23:00 must cover 05/11, so the bar ends on 06/11
const dayAfterEnd = (end) => (end.slice(11, 16) === "00:00" ? end.slice(0, 10) : addDays(end, 1).slice(0, 10));

const opts = (codes, group) => codes.map((c) => ({ value: c, label: label(group, c) }));

export default function CalendarPage() {
  const { user } = useAuth();
  const isCentral = user.role === "central_admin";

  const [meta, setMeta] = useState(null);
  const [banks, setBanks] = useState([]);
  const [range, setRange] = useState(null); // {start, end} in +01:00
  const [filters, setFilters] = useState(EMPTY_FILTERS);
  const [events, setEvents] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [openId, setOpenId] = useState(null);
  const [linkedEventResult, setLinkedEventResult] = useState(null);

  // ---- highlight coming from an alert ----
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const calendarRef = useRef(null);
  const hl = {
    alert: params.get("alert"),
    focus: params.get("event") ?? params.get("focus"),
    date: params.get("date"),
    from: params.get("from"),
    to: params.get("to"),
  };
  const linkedId = hl.focus;
  const resolvedLink = linkedEventResult?.id === linkedId ? linkedEventResult : null;
  const linkedEvent = resolvedLink?.event;
  const highlightDate = linkedEvent?.start ?? hl.date;
  const hasHighlight = Boolean(linkedId || (hl.alert && hl.from && hl.to));

  useEffect(() => {
    if (highlightDate) calendarRef.current?.getApi().gotoDate(naive(highlightDate));
  }, [highlightDate, meta]);

  useEffect(() => {
    if (!linkedId) return;
    let cancelled = false;
    setOpenId(null);
    setFilters(EMPTY_FILTERS);
    api.getEvent(linkedId)
      .then((event) => {
        if (!cancelled) setLinkedEventResult({ id: linkedId, event: event.event_id === linkedId ? event : null });
      })
      .catch(() => !cancelled && setLinkedEventResult({ id: linkedId, event: null }));
    return () => { cancelled = true; };
  }, [linkedId]);

  useEffect(() => {
    Promise.all([api.getMeta(), isCentral ? api.getBanks() : Promise.resolve([])])
      .then(([m, b]) => {
        setMeta(m);
        setBanks(b);
      })
      .catch((err) => setError(err.message));
  }, [isCentral]);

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
          return {
            id: e.event_id,
            title: e.title,
            // Events of 24 h or more go in the all-day row (bars), so week view doesn't draw day-long columns.
            ...(isMultiDay(e)
              ? { allDay: true, start: e.start.slice(0, 10), end: dayAfterEnd(e.end) }
              : { start: naive(e.start), end: naive(e.end) }),
            extendedProps: { status: e.status, bank: e.bank_id, confidential: e.visibility === "organisation_uniquement" },
            classNames: [isMultiDay(e) ? "" : "tf-short", e.event_id === hl.focus ? "ev-highlight" : ""].filter(Boolean),
          };
        })
        // The alert period, when the alert has no linked event: shaded background bands.
        // `to` is the start of the alert's last hour, so the band ends one hour later.
        // Month view only draws all-day bands (whole days); week view draws the exact hours.
        .concat(
          !hl.focus && hl.from && hl.to
            ? [
                { id: "__alert_period", start: hl.from.slice(0, 10), end: addDays(hl.to, 1).slice(0, 10), allDay: true,
                  display: "background", classNames: ["tf-hl-period"] },
                { id: "__alert_hours", start: naive(hl.from), end: naive(addHours(hl.to, 1)),
                  display: "background", classNames: ["tf-hl-period"] },
              ]
            : [],
        ),
    [events, filters, hl.focus, hl.from, hl.to],
  );
  const focusMissing = linkedEvent && !loading && range && !fcEvents.some((e) => e.id === linkedId);

  const set = (key) => (v) => setFilters((f) => ({ ...f, [key]: v }));

  return (
    <Stack gap="md">
      <Group justify="space-between" align="flex-end">
        <PageHeader title={fr.nav.calendar} />
        {loading && <Loader size="sm" />}
      </Group>

      <FilterBar active={countActive(filters)} onReset={() => setFilters(EMPTY_FILTERS)}
                 summary={fr.calendarCount(fcEvents.filter((e) => e.display !== "background").length)}>
        <FilterField label={fr.filters.source} wide>
          <SegmentedControl
            value={filters.source ?? "all"}
            onChange={(v) => set("source")(v === "all" ? null : v)}
            data={[{ value: "all", label: fr.filters.all }, ...opts(["calendar", "declared"], "source")]}
          />
        </FilterField>
        <FilterSelect label={fr.filters.status} value={filters.status} onChange={set("status")} data={opts(STATUSES, "eventStatus")} />
        <FilterSelect label={fr.filters.category} searchable value={filters.category} onChange={set("category")}
                      data={(meta?.categories ?? []).map((c) => ({ value: c.code, label: c.label_fr }))} />
        <FilterSelect label={fr.filters.channel} value={filters.channel} onChange={set("channel")} data={opts(CHANNELS, "channelsShort")} />
        {isCentral && (
          <FilterSelect label={fr.filters.bank} value={filters.bank_id} onChange={set("bank_id")} data={banks.map((b) => b.bank_id)} />
        )}
      </FilterBar>

      {/* Legend: colour + style + plain-words meaning of each status */}
      <div className="tf-cal-legend">
        <span className="tf-cal-legend-label">{fr.filters.status}</span>
        {STATUSES.map((s) => (
          <Tooltip key={s} label={fr.eventStatusHelp[s]} multiline w={280}>
            <div tabIndex={0}>
              <EventChip status={s} title={label("eventStatus", s)} />
            </div>
          </Tooltip>
        ))}
        <EventChip status="confirme" title={fr.confidential} confidential />
      </div>

      {error && <Alert color="red">{error}</Alert>}

      {hasHighlight && (
        <Alert color="satim" variant="light" icon={<Icon name="bell" size={18} />}>
          <Group justify="space-between" gap="sm" wrap="wrap">
            <div>
              <Text size="sm" fw={600}>
                {linkedEvent ? linkedEvent.title : linkedId ? (resolvedLink ? fr.ui.events.unavailable : fr.common.loading)
                  : fr.alert.highlightPeriod(hl.alert)}
              </Text>
              {linkedEvent && (
                <Text size="xs" c="dimmed">{fmtPeriod(linkedEvent.start, linkedEvent.end)}</Text>
              )}
              {linkedEvent && !focusMissing && (
                <Text size="xs" c="dimmed">{fr.ui.events.openHighlighted}</Text>
              )}
              {focusMissing && (
                <Text size="xs" c="dimmed">
                  {fr.alert.highlightMissing}
                </Text>
              )}
            </div>
            <Group gap="xs">
              {hl.alert && (
                <Button size="xs" variant="default" onClick={() => navigate(alertPath(hl.alert))}>
                  {fr.alert.backToAlerts}
                </Button>
              )}
              <Button size="xs" variant="subtle" onClick={() => setParams({}, { replace: true })}>
                {fr.alert.clearHighlight}
              </Button>
            </Group>
          </Group>
        </Alert>
      )}

      <Card withBorder radius="md" padding="md" className="tf-cal">
        {meta && (!linkedId || resolvedLink) ? (
          <FullCalendar
            ref={calendarRef}
            plugins={[dayGridPlugin, timeGridPlugin]}
            locale={frLocale}
            timeZone="UTC"
            now={naive(meta.as_of)}
            initialDate={highlightDate ? naive(highlightDate) : naive(addDays(meta.as_of, 1))}
            initialView="dayGridMonth"
            headerToolbar={{ left: "prev,next today", center: "title", right: "dayGridMonth,timeGridWeek" }}
            height="auto"
            dayMaxEvents={false} /* every event stays visible in the grid, no "+ n more" link */
            eventDisplay="block"
            eventInteractive
            dayHeaderFormat={{ weekday: "short" }}
            scrollTime="07:00:00" /* week view opens on the working day; night hours stay reachable */
            eventTimeFormat={{ hour: "2-digit", minute: "2-digit", hour12: false }}
            slotLabelFormat={{ hour: "2-digit", minute: "2-digit", hour12: false }}
            eventContent={(arg) =>
              arg.event.display === "background" ? null : (
                <EventChip
                  status={arg.event.extendedProps.status}
                  title={arg.event.title}
                  /* no time for all-day or midnight starts (whole-day events); week view shows hours on the axis */
                  time={arg.event.allDay || arg.view.type === "timeGridWeek" || arg.timeText === "00:00" ? null : arg.timeText}
                  bank={arg.event.extendedProps.bank}
                  confidential={arg.event.extendedProps.confidential}
                />
              )
            }
            nowIndicator
            events={fcEvents}
            datesSet={(info) => setRange({ start: toAlgiers(info.startStr), end: toAlgiers(info.endStr) })}
            eventClick={(info) => info.event.display !== "background" && setOpenId(info.event.id)}
            eventDidMount={(info) => {
              const e = events.find((x) => x.event_id === info.event.id);
              if (e) info.el.title = `${e.title}\n${label("eventStatus", e.status)} · ${categoryName(e.category)}${e.bank_id ? ` · ${e.bank_id}` : ""}`;
              const isTarget = info.event.id === linkedId && info.isStart;
              if (isTarget || info.event.id === "__alert_period") {
                requestAnimationFrame(() => {
                  if (!info.el.isConnected) return;
                  const smooth = !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
                  info.el.scrollIntoView({ block: "center", behavior: smooth ? "smooth" : "auto" });
                  if (isTarget) info.el.focus({ preventScroll: true });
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
                   preferredAlertId={openId === linkedId ? hl.alert : null}
                   renderWhatIf={(event) => calendarWhatIfActions(event, user).length ? (
                     <CalendarWhatIf key={event.event_id} event={event} user={user} banks={banks}
                                     preferredBank={filters.bank_id} />
                   ) : null} />
    </Stack>
  );
}
