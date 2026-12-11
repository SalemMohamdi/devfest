// Layout — header (app name, "situation au", user, logout) + sidebar whose menu depends on the role.
// Hiding a menu entry is NOT security: the server refuses the data for the wrong role anyway.
import { useEffect, useState } from "react";
import { AppShell, Badge, Burger, Button, Group, NavLink, Stack, Text, Title } from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { NavLink as RouterLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { api } from "../api/client.js";
import { useAuth } from "../auth/AuthContext.jsx";
import { fmtDateTime, fr, label } from "../i18n/fr.js";
import { MENU } from "../routes.js";

export default function Layout() {
  const { user, logout } = useAuth();
  const [opened, { toggle, close }] = useDisclosure();
  const [asOf, setAsOf] = useState(null);
  const location = useLocation();
  const navigate = useNavigate();

  useEffect(() => {
    api
      .getMeta()
      .then((m) => setAsOf(m.as_of))
      .catch(() => setAsOf(null));
  }, []);

  useEffect(close, [location.pathname, close]); // close the mobile menu after navigation

  // Go to /login first (with no "from" page), so the next person who logs in starts on their own dashboard.
  const onLogout = () => {
    navigate("/login", { replace: true });
    logout();
  };

  const items = MENU.filter((item) => item.roles.includes(user.role));

  return (
    <AppShell
      header={{ height: 60 }}
      navbar={{ width: 240, breakpoint: "sm", collapsed: { mobile: !opened } }}
      padding="md"
    >
      <AppShell.Header>
        <Group h="100%" px="md" justify="space-between" wrap="nowrap">
          <Group gap="sm" wrap="nowrap">
            <Burger opened={opened} onClick={toggle} hiddenFrom="sm" size="sm" />
            <Title order={4}>{fr.app.name}</Title>
            <Badge variant="light" color="gray" visibleFrom="md">
              {fr.app.syntheticData}
            </Badge>
          </Group>
          <Group gap="md" wrap="nowrap">
            {asOf && (
              <Text size="sm" c="dimmed" visibleFrom="sm">
                {fr.app.asOf} {fmtDateTime(asOf)}
              </Text>
            )}
            <Stack gap={0} align="flex-end" visibleFrom="xs">
              <Text size="sm" fw={500}>
                {user.full_name}
              </Text>
              <Text size="xs" c="dimmed">
                {label("roles", user.role)}
                {user.bank_id ? ` · ${user.bank_id}` : ""}
              </Text>
            </Stack>
            <Button variant="default" size="xs" onClick={onLogout}>
              {fr.nav.logout}
            </Button>
          </Group>
        </Group>
      </AppShell.Header>

      <AppShell.Navbar p="xs">
        {items.map((item) => (
          <NavLink
            key={item.path}
            component={RouterLink}
            to={item.path}
            end={item.path === "/"}
            label={fr.nav[item.key]}
            active={item.path === "/" ? location.pathname === "/" : location.pathname.startsWith(item.path)}
          />
        ))}
      </AppShell.Navbar>

      <AppShell.Main>
        <Outlet />
      </AppShell.Main>
    </AppShell>
  );
}
