// Layout — header (brand, demo clock, alert bell, user) + sidebar whose menu depends on the role.
// Hiding a menu entry is NOT security: the server refuses the data for the wrong role anyway.
// The clock shown is the platform's demo clock (AS_OF from /meta), never the laptop's time (CLAUDE.md §7.4).
import { useEffect, useState } from "react";
import {
  ActionIcon, AppShell, Avatar, Badge, Box, Burger, Button, Group, Indicator, Loader, NavLink, Popover,
  ScrollArea, Stack, Text, Tooltip,
} from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { Link, NavLink as RouterLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { api } from "../api/client.js";
import { useAuth } from "../auth/AuthContext.jsx";
import { fmtDateTime, fr, label } from "../i18n/fr.js";
import { MENU, WALL } from "../routes.js";
import AlertItem from "./AlertItem.jsx";
import Icon from "./Icon.jsx";

/** Plain "TF" monogram in brand red. Not the SATIM logo (we don't reproduce an official logo). */
export function BrandMark({ size = 34 }) {
  return (
    <Box w={size} h={size} bg="satim.6" c="white" fw={800} fz={size * 0.42}
         style={{ display: "grid", placeItems: "center", borderRadius: 4, letterSpacing: -0.5, flexShrink: 0 }}>
      TF
    </Box>
  );
}

const initials = (name = "") =>
  name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase() || "?";

export default function Layout() {
  const { user, logout } = useAuth();
  const [opened, { toggle, close }] = useDisclosure();
  const [asOf, setAsOf] = useState(null);
  const [openAlerts, setOpenAlerts] = useState(null);
  const [previewOpened, setPreviewOpened] = useState(false);
  const [previewError, setPreviewError] = useState(null);
  const location = useLocation();
  const navigate = useNavigate();

  useEffect(() => {
    api.getMeta().then((m) => setAsOf(m.as_of)).catch(() => setAsOf(null));
  }, []);

  // Read new alerts for this account again when the preview is toggled or the user navigates.
  useEffect(() => {
    let cancelled = false;
    api
      .getAlerts({ status: "nouvelle" })
      .then((list) => {
        if (cancelled) return;
        setOpenAlerts(list);
        setPreviewError(null);
      })
      .catch((err) => {
        if (cancelled) return;
        setOpenAlerts(null);
        setPreviewError(err.message);
      });
    return () => {
      cancelled = true;
    };
  }, [location.key, previewOpened]);

  useEffect(() => setPreviewOpened(false), [location.key]);
  useEffect(close, [location.pathname, close]); // close the mobile menu after navigation

  // Go to /login first (with no "from" page), so the next person who logs in starts on their own dashboard.
  const onLogout = () => {
    navigate("/login", { replace: true });
    logout();
  };

  const items = MENU.filter((item) => item.roles.includes(user.role));

  return (
    <AppShell header={{ height: 64 }} navbar={{ width: 232, breakpoint: "sm", collapsed: { mobile: !opened } }}
              padding="lg">
      <AppShell.Header style={{ borderBottom: "1px solid var(--mantine-color-gray-3)" }}>
        <Group h="100%" px="md" justify="space-between" wrap="nowrap">
          <Group gap="sm" wrap="nowrap">
            <Burger opened={opened} onClick={toggle} hiddenFrom="sm" size="sm" />
            <BrandMark />
            <Stack gap={0}>
              <Text fw={750} fz="lg" lh={1.15} c="satim.7">
                {fr.app.name}
              </Text>
              <Text size="xs" c="dimmed" visibleFrom="md">
                {fr.app.subtitle}
              </Text>
            </Stack>
            <Badge variant="outline" color="gray" visibleFrom="lg" ml="sm">
              {fr.app.syntheticData}
            </Badge>
          </Group>

          <Group gap="md" wrap="nowrap">
            {asOf && (
              <Tooltip label={fr.app.demoClock} withArrow multiline w={260}>
                <Group gap={6} visibleFrom="sm" wrap="nowrap">
                  <Icon name="clock" size={16} color="var(--mantine-color-gray-6)" />
                  <Text size="sm" c="dimmed" className="tf-num">
                    {fr.app.asOf} {fmtDateTime(asOf)}
                  </Text>
                </Group>
              </Tooltip>
            )}
            <Popover opened={previewOpened} onChange={setPreviewOpened} position="bottom-end" offset={10}
                     width={360} shadow="md" radius="md" trapFocus returnFocus>
              <Indicator label={openAlerts?.length || null} disabled={!openAlerts?.length} color="satim" size={16} offset={4}>
                <Popover.Target>
                  <ActionIcon variant={previewOpened ? "light" : "subtle"} color={previewOpened ? "satim" : "gray"}
                              size="lg" aria-label={fr.alert.notifications} onClick={() => setPreviewOpened((open) => !open)}>
                    <Icon name="bell" size={20} />
                  </ActionIcon>
                </Popover.Target>
              </Indicator>
              <Popover.Dropdown maw="calc(100vw - 24px)">
                <Stack gap="sm">
                  <Text fw={700}>{fr.alert.notifications}</Text>
                  {previewError ? (
                    <Text size="sm" c="dimmed">{previewError}</Text>
                  ) : openAlerts === null ? (
                    <Loader size="sm" aria-label={fr.common.loading} />
                  ) : openAlerts.length === 0 ? (
                    <Text size="sm" c="dimmed">{fr.ui.kpi.alertsNone}</Text>
                  ) : (
                    <ScrollArea.Autosize mah={275}>
                      {openAlerts.slice(0, 3).map((alert) => (
                        <AlertItem key={alert.alert_id} alert={alert} showBank={user.role === "central_admin"} />
                      ))}
                    </ScrollArea.Autosize>
                  )}
                  <Button component={Link} to="/alerts" variant="light" size="xs" fullWidth>
                    {fr.ui.alertsPanel.all}
                  </Button>
                </Stack>
              </Popover.Dropdown>
            </Popover>
            <Group gap="xs" wrap="nowrap" visibleFrom="xs">
              <Avatar color="satim" radius="xl" size={32}>
                {initials(user.full_name)}
              </Avatar>
              <Stack gap={0}>
                <Text size="sm" fw={600} lh={1.2}>
                  {user.full_name}
                </Text>
                <Text size="xs" c="dimmed">
                  {label("roles", user.role)}
                  {user.bank_id ? ` · ${user.bank_id}` : ""}
                </Text>
              </Stack>
            </Group>
            <Tooltip label={fr.nav.logout} withArrow>
              <ActionIcon variant="default" size="lg" onClick={onLogout} aria-label={fr.nav.logout}>
                <Icon name="logout" size={18} />
              </ActionIcon>
            </Tooltip>
          </Group>
        </Group>
      </AppShell.Header>

      <AppShell.Navbar p="xs" style={{ borderRight: "1px solid var(--mantine-color-gray-3)" }}>
        <AppShell.Section grow className="tf-nav">
          {items.map((item) => (
            <NavLink
              key={item.path}
              component={RouterLink}
              to={item.path}
              end={item.path === "/"}
              label={fr.nav[item.key]}
              leftSection={<Icon name={item.icon} size={18} />}
              color="satim"
              variant="light"
              fw={500}
              mb={2}
              active={item.path === "/" ? location.pathname === "/" : location.pathname.startsWith(item.path)}
            />
          ))}
        </AppShell.Section>
        <AppShell.Section>
          {WALL.roles.includes(user.role) && (
            <Button component={Link} to={WALL.path} variant="default" fullWidth size="xs" mb="xs"
                    leftSection={<Icon name="monitor" size={15} />}>
              {fr.nav.wall}
            </Button>
          )}
          <Group gap={6} px={6} pb={4} wrap="nowrap">
            <Box w={8} h={8} bg="green.6" style={{ borderRadius: 8, flexShrink: 0 }} />
            <Text size="xs" c="dimmed">
              {fr.app.syntheticData}
            </Text>
          </Group>
        </AppShell.Section>
      </AppShell.Navbar>

      <AppShell.Main className="tf-main">
        <Box maw={1500} mx="auto">
          <Outlet />
        </Box>
      </AppShell.Main>
    </AppShell>
  );
}
