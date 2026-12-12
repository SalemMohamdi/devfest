// AlertCard — one "Pic de volume attendu" alert as a compact, clickable card (owner: M4).
// The card answers three questions at a glance: how big (+50 %), where (bank · channel), when (date + hours).
// The card opens AlertDetail. Linked events have their own calendar links.
// Props:
//   alert    : alert object from GET /api/alerts (ARCHITECTURE.md §7.4)
//   onOpen   : (alert) => void, called on click / Enter / Space
//   selected : optional boolean, outlines the card whose details are open
import { Badge, Group, Text, UnstyledButton } from "@mantine/core";
import { colors, fr, label } from "../i18n/fr.js";
import { linkedIds, signedPct } from "../utils/ops.js";
import Icon from "./Icon.jsx";
import LinkedEvents from "./LinkedEvents.jsx";

const ddmm = (iso) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;
const hh = (iso) => `${iso.slice(11, 13)}h`;

/** "05/11 · 10h–22h" (same day) or "05/11 10h → 06/11 02h". String slicing only: never the browser's timezone. */
export function shortPeriod(start, end) {
  if (!end || end === start) return `${ddmm(start)} · ${hh(start)}`; // one-hour alert (+1 h horizon)
  if (start.slice(0, 10) === end.slice(0, 10)) return `${ddmm(start)} · ${hh(start)}–${hh(end ?? start)}`;
  return `${ddmm(start)} ${hh(start)} → ${ddmm(end)} ${hh(end)}`;
}

export default function AlertCard({ alert: a, onOpen, selected = false, highlighted = false, eventsById }) {
  const color = colors.priority[a.priority];
  const where = a.channel ? label("channelsShort", a.channel) : fr.alert.bankTotal;
  const linked = linkedIds(a).length;

  return (
    <div className="tf-alert-card" data-status={a.status} data-selected={selected || undefined}
         data-highlighted={highlighted || undefined} style={{ "--tf-alert-color": `var(--mantine-color-${color}-6)` }}>
      <UnstyledButton id={`alert-${a.alert_id}`} className="tf-alert-card-button" onClick={() => onOpen?.(a)}
                      aria-label={fr.alert.openDetails(a.alert_id)} aria-haspopup="dialog">
        <div className="tf-alert-gap">
          <Text fz={22} fw={750} lh={1} className="tf-num" c={`${color}.7`}>
            {signedPct(a.pct_vs_normal)}
          </Text>
          <Text fz={11} c="dimmed" mt={4}>
            {fr.alert.vsUsualShort}
          </Text>
        </div>

        <div className="tf-alert-body">
          <Text fw={650} size="sm" truncate>
            {fr.alert.title}
          </Text>
          <Text size="xs" c="dimmed" truncate mt={2}>
            {a.bank_id} · {where}
          </Text>
          <Group gap={6} mt={8} wrap="wrap">
            <Badge size="sm" variant="light" color="gray" leftSection={<Icon name="clock" size={12} />} className="tf-num">
              {shortPeriod(a.start, a.end)}
            </Badge>
            <Badge size="sm" variant="light" color={color}>
              {fr.alert.priority[a.priority]}
            </Badge>
            <Badge size="sm" variant="dot" color={colors.alertStatus[a.status]}>
              {fr.alert.status[a.status]}
            </Badge>
            <Badge size="sm" variant="outline" color="gray">
              {label("horizons", a.horizon)}
            </Badge>
            {linked > 0 && (
              <Badge size="sm" variant="light" color="teal" leftSection={<Icon name="calendar" size={12} />}>
                {linked}
              </Badge>
            )}
            {a.capacity_pct != null && (
              <Badge size="sm" variant="light" color="orange" className="tf-num">
                {fr.alert.capacityShort(a.capacity_pct)}
              </Badge>
            )}
          </Group>
        </div>

        <Icon name="chevronRight" size={18} color="var(--tf-muted)" style={{ alignSelf: "center" }} />
      </UnstyledButton>
      {linked > 0 && (
        <div className="tf-alert-links"><LinkedEvents alert={a} eventsById={eventsById} compact /></div>
      )}
    </div>
  );
}
