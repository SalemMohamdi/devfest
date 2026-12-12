// NotificationBell — header bell with a pop-up list of open alerts ("nouvelle").
// The red dot counts alerts the user has NOT SEEN yet; opening the pop-up marks them as seen.
// "Seen" is only a display state kept in this browser (localStorage, per user). It is NOT an acknowledgement:
// acknowledging an alert stays a human action with a comment, on the Alerts page (CLAUDE.md §7.3).
import { useEffect, useMemo, useState } from "react";
import { ActionIcon, Anchor, Badge, Button, Group, Indicator, Loader, Popover, ScrollArea, Stack, Text, UnstyledButton } from "@mantine/core";
import { useLocalStorage } from "@mantine/hooks";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { colors, fmtPeriod, fr, label } from "../i18n/fr.js";
import Icon from "./Icon.jsx";

const PRIORITY_ORDER = { haute: 0, moyenne: 1, basse: 2 };
const MAX_SHOWN = 6;

export default function NotificationBell({ userId, alerts, error, onOpened }) {
  const [opened, setOpened] = useState(false);
  const [seen, setSeen] = useLocalStorage({ key: `tf_seen_alerts_${userId}`, defaultValue: [] });
  const [freshWhenOpened, setFreshWhenOpened] = useState([]); // keeps the "Nouveau" dots visible while the pop-up is open
  const navigate = useNavigate();
  const { key: locationKey } = useLocation();

  useEffect(() => setOpened(false), [locationKey]);

  const list = useMemo(
    () => [...(alerts ?? [])].sort((a, b) =>
      PRIORITY_ORDER[a.priority] - PRIORITY_ORDER[b.priority] || a.start.localeCompare(b.start)),
    [alerts],
  );
  const unseen = list.filter((a) => !seen.includes(a.alert_id));

  // Forget ids that are no longer open, so the stored list stays small.
  useEffect(() => {
    if (!alerts) return;
    const open = new Set(alerts.map((a) => a.alert_id));
    if (seen.some((id) => !open.has(id))) setSeen(seen.filter((id) => open.has(id)));
  }, [alerts]); // eslint-disable-line react-hooks/exhaustive-deps

  const onChange = (value) => {
    if (value) {
      onOpened?.();
      setFreshWhenOpened(unseen.map((a) => a.alert_id));
      setSeen(list.map((a) => a.alert_id)); // opening = seen: the red dot goes away
    }
    setOpened(value);
  };

  const openAlert = (id) => {
    setOpened(false);
    navigate(`/alerts?open=${encodeURIComponent(id)}`);
  };

  return (
    <Popover opened={opened} onChange={onChange} position="bottom-end" width="min(380px, calc(100vw - 24px))" shadow="lg" radius="md"
             withArrow arrowPosition="center" trapFocus returnFocus>
      <Popover.Target>
        <Indicator label={unseen.length || null} disabled={!unseen.length} color="satim" size={18} offset={5}
                   className={unseen.length ? "tf-bell-dot" : undefined}>
          <ActionIcon variant={opened ? "light" : "subtle"} color={opened ? "satim" : "gray"} size="lg"
                      onClick={() => onChange(!opened)}
                      aria-label={unseen.length ? fr.notif.ariaUnseen(unseen.length) : fr.notif.title}
                      aria-haspopup="dialog" aria-expanded={opened}>
            <Icon name="bell" size={20} />
          </ActionIcon>
        </Indicator>
      </Popover.Target>

      <Popover.Dropdown p={0} className="tf-notif">
        <Group justify="space-between" px="md" py="sm" className="tf-notif-head">
          <div>
            <Text fw={750} size="sm">{fr.notif.title}</Text>
            {alerts && !error && <Text size="xs" c="dimmed">{fr.notif.subtitle(list.length)}</Text>}
          </div>
          {freshWhenOpened.length > 0 && (
            <Badge color="satim" variant="light" size="sm">{fr.notif.newCount(freshWhenOpened.length)}</Badge>
          )}
        </Group>

        {error || !alerts ? (
          <Stack align="center" p="md">
            {error ? <Text size="sm" c="dimmed">{error}</Text> : <Loader size="sm" aria-label={fr.common.loading} />}
          </Stack>
        ) : list.length === 0 ? (
          <Stack align="center" gap={6} py="xl" px="md">
            <Icon name="check" size={26} color="var(--mantine-color-green-6)" />
            <Text size="sm" c="dimmed" ta="center">{fr.notif.empty}</Text>
          </Stack>
        ) : (
          <ScrollArea.Autosize mah={360} type="auto">
            {list.slice(0, MAX_SHOWN).map((a) => {
              const fresh = freshWhenOpened.includes(a.alert_id);
              return (
                <UnstyledButton key={a.alert_id} className="tf-notif-item" data-fresh={fresh || undefined}
                                onClick={() => openAlert(a.alert_id)} aria-label={fr.alert.openDetails(a.alert_id)}>
                  <span className="tf-notif-bar" style={{ background: `var(--mantine-color-${colors.priority[a.priority]}-6)` }} />
                  <Stack gap={2} style={{ flex: 1, minWidth: 0 }}>
                    <Group justify="space-between" wrap="nowrap" gap="xs">
                      <Text size="sm" fw={650} truncate>{fr.alert.title}</Text>
                      <Badge size="xs" color={colors.priority[a.priority]}>{fr.alert.priority[a.priority]}</Badge>
                    </Group>
                    <Text size="xs" c="dimmed" truncate>
                      {a.bank_id} · {a.channel ? label("channelsShort", a.channel) : fr.alert.bankTotal} · {label("horizons", a.horizon)}
                    </Text>
                    <Text size="xs" c="dimmed">{fmtPeriod(a.start, a.end)}</Text>
                  </Stack>
                  {fresh && <span className="tf-notif-fresh" aria-label={fr.notif.fresh} />}
                </UnstyledButton>
              );
            })}
          </ScrollArea.Autosize>
        )}

        <Group justify="space-between" px="md" py="sm" className="tf-notif-foot">
          <Text size="xs" c="dimmed">{fr.notif.ackHint}</Text>
          <Anchor component={Link} to="/alerts" size="sm" fw={600} onClick={() => setOpened(false)}>
            {fr.notif.seeAll}
          </Anchor>
        </Group>
        {list.length > MAX_SHOWN && (
          <Button component={Link} to="/alerts" variant="subtle" color="gray" size="xs" fullWidth radius={0}
                  onClick={() => setOpened(false)}>
            {fr.notif.more(list.length - MAX_SHOWN)}
          </Button>
        )}
      </Popover.Dropdown>
    </Popover>
  );
}
