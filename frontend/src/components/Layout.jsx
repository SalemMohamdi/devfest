// Layout — header (brand, demo clock, alert bell) + a grouped sidebar whose menu depends on the role.
// Hiding a menu entry is NOT security: the server refuses the data for the wrong role anyway.
// The clock shown is the platform's demo clock (AS_OF from /meta), never the laptop's time (CLAUDE.md §7.4).
//
// Sidebar:
//   - desktop: expanded (labels) or collapsed (icons + tooltips); the choice is saved in localStorage
//   - mobile : a Drawer (overlay, focus trap, Esc to close) opened from the burger
//   - sections from routes.js (NAV_GROUPS), active item = gradient pill, user block + logout at the bottom
import { useCallback, useEffect, useState } from "react";
import {
  ActionIcon, AppShell, Avatar, Badge, Box, Burger, Drawer, Group, ScrollArea, Stack, Text, Tooltip, UnstyledButton,
} from "@mantine/core";
import { useDisclosure, useLocalStorage } from "@mantine/hooks";
import { NavLink as RouterLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { api } from "../api/client.js";
import { useAuth } from "../auth/AuthContext.jsx";
import { fmtDateTime, fr, label } from "../i18n/fr.js";
import useAssistant from "../hooks/useAssistant.js";
import { ASSISTANT_PATH, MENU, NAV_GROUPS, WALL } from "../routes.js";
import { tokens } from "../theme.js";
import AssistantWidget from "./AssistantWidget.jsx";
import Icon from "./Icon.jsx";
import NotificationBell from "./NotificationBell.jsx";
import { PeakCastLogo, PeakMark } from "./Logo.jsx";

/** PeakCast peak mark (the red curve of the logo). Our own mark, not the SATIM logo. */
export function BrandMark({ size = 34 }) {
  return <PeakMark size={size} />;
}

const initials = (name = "") =>
  name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase() || "?";

const isActive = (item, pathname) => (item.path === "/" ? pathname === "/" : pathname.startsWith(item.path));

/** One menu entry. In collapsed mode the label becomes a tooltip (and stays the accessible name). */
function NavItem({ item, collapsed, active, badge }) {
  const text = fr.nav[item.key];
  return (
    <Tooltip label={text} position="right" withArrow disabled={!collapsed} openDelay={150}>
      <RouterLink to={item.path} end={item.path === "/"} className="tf-nav-item" data-active={active || undefined}
                  aria-current={active ? "page" : undefined} aria-label={collapsed ? text : undefined}>
        <span className="tf-nav-icon">
          <Icon name={item.icon} size={19} />
          {badge > 0 && collapsed && <span className="tf-nav-dot" aria-hidden="true" />}
        </span>
        {!collapsed && <span className="tf-nav-label">{text}</span>}
        {!collapsed && badge > 0 && (
          <Badge size="xs" variant="filled" color="satim" circle={badge < 10} className="tf-num">
            {badge}
          </Badge>
        )}
      </RouterLink>
    </Tooltip>
  );
}

/** The menu itself, shared by the desktop sidebar and the mobile drawer. */
function SidebarContent({ user, collapsed, pathname, openAlerts, onLogout, onToggle }) {
  const items = MENU.filter((item) => item.nav !== false && item.roles.includes(user.role));
  const groups = NAV_GROUPS.map((g) => ({ key: g, items: items.filter((i) => i.group === g) })).filter((g) => g.items.length);
  const roleLine = `${label("roles", user.role)}${user.bank_id ? ` · ${user.bank_id}` : ""}`;

  return (
    <Stack h="100%" gap={0}>
      <ScrollArea flex={1} type="never" px={collapsed ? 10 : 12} pt="sm">
        <nav aria-label={fr.sidebar.menu}>
          {groups.map((g) => (
            <div key={g.key} className="tf-nav-group">
              {collapsed ? (
                <div className="tf-nav-sep" role="presentation" />
              ) : (
                <Text className="tf-nav-heading" component="div">
                  {fr.navGroups[g.key]}
                </Text>
              )}
              {g.items.map((item) => (
                <NavItem key={item.key} item={item} collapsed={collapsed} active={isActive(item, pathname)}
                         badge={item.key === "alerts" ? openAlerts ?? 0 : 0} />
              ))}
            </div>
          ))}
        </nav>
      </ScrollArea>

      <Box px={collapsed ? 10 : 12} pb="sm" pt="xs" className="tf-sidebar-foot">
        {WALL.roles.includes(user.role) && (
          <Tooltip label={fr.nav.wall} position="right" withArrow disabled={!collapsed}>
            <RouterLink to={WALL.path} className="tf-nav-item tf-nav-item--quiet" aria-label={collapsed ? fr.nav.wall : undefined}>
              <span className="tf-nav-icon">
                <Icon name="monitor" size={18} />
              </span>
              {!collapsed && <span className="tf-nav-label">{fr.nav.wall}</span>}
            </RouterLink>
          </Tooltip>
        )}

        <div className="tf-user" data-collapsed={collapsed || undefined}>
          <Tooltip label={`${user.full_name} · ${roleLine}`} position="right" withArrow disabled={!collapsed}>
            <Avatar color="satim" variant="filled" radius="xl" size={34}>
              {initials(user.full_name)}
            </Avatar>
          </Tooltip>
          {!collapsed && (
            <Stack gap={0} style={{ minWidth: 0, flex: 1 }}>
              <Text size="sm" fw={600} lh={1.2} truncate>
                {user.full_name}
              </Text>
              <Text size="xs" c="dimmed" truncate>
                {roleLine}
              </Text>
            </Stack>
          )}
          <Tooltip label={fr.nav.logout} withArrow position="right">
            <ActionIcon variant="subtle" color="gray" size="lg" onClick={onLogout} aria-label={fr.nav.logout}>
              <Icon name="logout" size={18} />
            </ActionIcon>
          </Tooltip>
        </div>

        {onToggle && (
          <UnstyledButton className="tf-collapse" onClick={onToggle} aria-expanded={!collapsed}
                          aria-label={collapsed ? fr.sidebar.grow : fr.sidebar.shrink}>
            <Icon name={collapsed ? "chevronRight" : "chevronLeft"} size={16} />
            {!collapsed && <span>{fr.sidebar.shrink}</span>}
          </UnstyledButton>
        )}
      </Box>
    </Stack>
  );
}

export default function Layout() {
  const { user, logout } = useAuth();
  const [drawerOpen, { toggle: toggleDrawer, close: closeDrawer }] = useDisclosure();
  const [collapsed, setCollapsed] = useLocalStorage({ key: "tf_sidebar_collapsed", defaultValue: false });
  const [asOf, setAsOf] = useState(null);
  const [alertError, setAlertError] = useState(null);
  const [alertList, setAlertList] = useState(null); // open ("nouvelle") alerts in the user's scope
  const location = useLocation();
  const navigate = useNavigate();

  // The assistant: one conversation for the floating panel and the full page.
  const [chatOpen, { toggle: toggleChat, close: closeChat }] = useDisclosure(false);
  const onAssistantPage = location.pathname === ASSISTANT_PATH;
  const assistant = useAssistant(user, chatOpen || onAssistantPage);
  // A link in an answer may point to the page already shown (another alert, a new draft): reopen that page.
  const [visit, setVisit] = useState(0);
  const onFollowLink = () => {
    setVisit((v) => v + 1);
    if (window.matchMedia("(max-width: 48em)").matches) closeChat(); // on a phone the panel hides the page
  };

  useEffect(() => {
    api.getMeta().then((m) => setAsOf(m.as_of)).catch(() => setAsOf(null));
  }, []);

  const loadAlerts = useCallback(() => {
    api.getAlerts({ status: "nouvelle" })
      .then((list) => {
        setAlertList(list.filter((a) => a.status === "nouvelle"));
        setAlertError(null);
      })
      .catch((error) => setAlertError(error.message));
  }, []);

  // Refresh after navigation, when opening the bell, and while the app stays on one page.
  useEffect(() => {
    loadAlerts();
    const timer = setInterval(loadAlerts, 60_000);
    return () => clearInterval(timer);
  }, [location.key, loadAlerts]);
  // Red badges (bell + sidebar) count alerts NOT SEEN yet. Opening the bell or the Alerts page marks them seen.
  // Same localStorage key as NotificationBell, so both badges clear together.
  const [seen, setSeen] = useLocalStorage({ key: `tf_seen_alerts_${user.user_id}`, defaultValue: [] });
  const openAlerts = alertList ? alertList.filter((a) => !seen.includes(a.alert_id)).length : null;
  useEffect(() => {
    if (location.pathname === "/alerts" && alertList?.some((a) => !seen.includes(a.alert_id))) {
      setSeen(alertList.map((a) => a.alert_id));
    }
  }, [location.pathname, alertList]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(closeDrawer, [location.pathname, closeDrawer]); // close the mobile menu after navigation

  // Go to /login first (with no "from" page), so the next person who logs in starts on their own dashboard.
  const onLogout = () => {
    navigate("/login", { replace: true });
    logout();
  };

  const width = collapsed ? tokens.sidebar.collapsed : tokens.sidebar.expanded;

  return (
    <AppShell header={{ height: 64 }} navbar={{ width, breakpoint: "sm", collapsed: { mobile: true } }}
              padding="lg" transitionDuration={240} transitionTimingFunction="ease">
      <AppShell.Header className="tf-header">
        <Group h="100%" px="md" justify="space-between" wrap="nowrap">
          <Group gap="sm" wrap="nowrap">
            <Burger opened={drawerOpen} onClick={toggleDrawer} hiddenFrom="sm" size="sm" aria-label={fr.sidebar.menu} />
            <Stack gap={2}>
              <PeakCastLogo height={26} title={fr.app.name} />
              <Text size="xs" c="dimmed" visibleFrom="md" lh={1.1}>
                {fr.app.subtitle}
              </Text>
            </Stack>
            <Badge variant="outline" color="gray" visibleFrom="lg" ml="sm">
              {fr.app.syntheticData}
            </Badge>
          </Group>

          <Group gap="sm" wrap="nowrap">
            {asOf && (
              <Tooltip label={fr.app.demoClock} withArrow multiline w={260}>
                <Group gap={6} wrap="nowrap" className="tf-clock" tabIndex={0}>
                  <Icon name="clock" size={16} color="var(--tf-muted)" />
                  <Text size="sm" c="dimmed" className="tf-num" visibleFrom="sm">
                    {fr.app.asOf} {fmtDateTime(asOf)}
                  </Text>
                  {/* phones: date + hour only, the demo clock stays visible everywhere */}
                  <Text size="xs" c="dimmed" className="tf-num" hiddenFrom="sm">
                    {fmtDateTime(asOf).slice(0, 16)}
                  </Text>
                </Group>
              </Tooltip>
            )}
            <NotificationBell userId={user.user_id} alerts={alertList} error={alertError} onOpened={loadAlerts} />
          </Group>
        </Group>
      </AppShell.Header>

      <AppShell.Navbar className="tf-sidebar" data-collapsed={collapsed || undefined}>
        <SidebarContent user={user} collapsed={collapsed} pathname={location.pathname} openAlerts={openAlerts}
                        onLogout={onLogout} onToggle={() => setCollapsed((c) => !c)} />
      </AppShell.Navbar>

      <Drawer opened={drawerOpen} onClose={closeDrawer} size={tokens.sidebar.expanded + 32} padding={0} hiddenFrom="sm"
              title={<PeakCastLogo height={24} title={fr.app.name} />}
              classNames={{ body: "tf-drawer-body", header: "tf-drawer-header" }} closeButtonProps={{ "aria-label": fr.common.close }}>
        <SidebarContent user={user} collapsed={false} pathname={location.pathname} openAlerts={openAlerts}
                        onLogout={onLogout} />
      </Drawer>

      <AppShell.Main className="tf-main">
        <div className="tf-progress" aria-hidden="true" />
        {/* key = path: each page fades in once when it opens (off for prefers-reduced-motion) */}
        <Box maw={1500} mx="auto" pb={72} key={`${location.pathname}-${visit}`} className="tf-page-enter">
          <Outlet context={{ assistant }} />
        </Box>
      </AppShell.Main>

      {!onAssistantPage && (
        <AssistantWidget assistant={assistant} opened={chatOpen} onToggle={toggleChat} onClose={closeChat}
                         onFollowLink={onFollowLink} />
      )}
    </AppShell>
  );
}
