// Login page (FE-2): one button per demo account (one per role and bank) + the classic id/password form.
//
// Demo buttons come from GET /auth/demo-accounts (the server only answers when DEMO_MODE=true).
// Password: never written in the code (CLAUDE.md §7.11). A button logs in at once when
//   - mock mode is on (no password needed), or
//   - frontend/.env sets VITE_DEMO_PASSWORD (same value as DEMO_PASSWORD in the root .env, local demo only).
// Otherwise the button fills in the id and moves the cursor to the password field.
import { useEffect, useRef, useState } from "react";
import {
  Alert, Badge, Box, Button, Divider, Group, Paper, PasswordInput, SimpleGrid, Stack, Text, TextInput, Title,
} from "@mantine/core";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { api, USE_MOCK } from "../api/client.js";
import { useAuth } from "../auth/AuthContext.jsx";
import { fr, label } from "../i18n/fr.js";
import { MENU } from "../routes.js";
import Icon from "../components/Icon.jsx";
import { BrandMark } from "../components/Layout.jsx";

const DEMO_PASSWORD = import.meta.env.VITE_DEMO_PASSWORD || "";
const ROLE_COLOR = { central_admin: "satim", bank_admin: "gray", bank_user: "gray" };

/** Central admin first, then per bank: its admin + its first user (one button per role and bank). */
function pickDemoAccounts(accounts) {
  const central = accounts.filter((a) => a.role === "central_admin").slice(0, 1);
  const banks = [...new Set(accounts.map((a) => a.bank_id).filter(Boolean))].sort();
  const perBank = banks.map((bank) => ({
    bank,
    accounts: ["bank_admin", "bank_user"]
      .map((role) => accounts.find((a) => a.bank_id === bank && a.role === role))
      .filter(Boolean),
  }));
  return { central, perBank };
}

/** Left panel (large screens only): what the platform does, on the brand gradient, with a small SVG drawing.
 *  Decorative motion only (line drawing + one pulsing peak), off for prefers-reduced-motion. No 3D, ~2 KB. */
function LoginPanel() {
  return (
    <aside className="tf-login-panel">
      <Group gap="sm" wrap="nowrap">
        <Box className="tf-brandmark" w={40} h={40} fz={17} style={{ background: "rgba(255,255,255,0.16)", boxShadow: "none" }}
             aria-hidden="true">
          TF
        </Box>
        <Text fw={700} fz="lg">
          {fr.app.name}
        </Text>
      </Group>

      <Stack gap="lg">
        <Title order={1} c="white" fz={30} lh={1.2} maw={420}>
          {fr.auth.panelTitle}
        </Title>
        <Text component="p" m={0} maw={420}>
          {fr.auth.panelText}
        </Text>
        <svg className="tf-login-art" viewBox="0 0 460 170" role="img" aria-label={fr.auth.panelArt}>
          <path d="M250 96 L280 80 L310 88 L340 52 L370 70 L400 40 L430 64 L460 58 L460 118 L430 120 L400 96 L370 116 L340 104 L310 128 L280 118 L250 120 Z"
                fill="rgba(255,255,255,0.16)" className="tf-fade" />
          <line x1="250" y1="10" x2="250" y2="160" stroke="rgba(255,255,255,0.5)" strokeDasharray="4 4" />
          <path className="tf-draw" d="M0 120 L30 104 L60 116 L90 84 L120 100 L150 76 L180 98 L210 90 L250 108"
                fill="none" stroke="#fff" strokeWidth="2.5" strokeLinejoin="round" />
          <path className="tf-fade" d="M250 108 L280 99 L310 108 L340 78 L370 93 L400 68 L430 92 L460 88"
                fill="none" stroke="#fff" strokeOpacity="0.85" strokeWidth="2.5" strokeDasharray="7 5" strokeLinejoin="round" />
          <circle className="tf-pulse" cx="400" cy="68" r="6" fill="#fff" />
        </svg>
        <Stack gap={8}>
          {fr.auth.panelPoints.map((t) => (
            <Group key={t} gap={10} wrap="nowrap">
              <Icon name="check" size={16} />
              <Text size="sm" c="white">
                {t}
              </Text>
            </Group>
          ))}
        </Stack>
      </Stack>

      <Text size="xs" c="white" opacity={0.85}>
        {fr.app.syntheticData}
      </Text>
    </aside>
  );
}

function DemoButton({ account, onPick, busy }) {
  return (
    <Button
      variant="light"
      color={ROLE_COLOR[account.role]}
      onClick={() => onPick(account.user_id)}
      loading={busy === account.user_id}
      disabled={Boolean(busy) && busy !== account.user_id}
      fullWidth
      justify="flex-start"
      h="auto"
      py={6}
    >
      <Stack gap={0} align="flex-start">
        <Text size="sm" fw={500}>
          {label("roles", account.role)}
        </Text>
        <Text size="xs" c="dimmed">
          {account.user_id}
        </Text>
      </Stack>
    </Button>
  );
}

export default function Login() {
  const { user, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const passwordRef = useRef(null);
  const [userId, setUserId] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(null); // user_id being logged in, or "form"
  const [demo, setDemo] = useState(null);

  useEffect(() => {
    api
      .getDemoAccounts()
      .then((accounts) => setDemo(pickDemoAccounts(accounts)))
      .catch(() => setDemo(null)); // DEMO_MODE off -> 404 -> no buttons, the form still works
  }, []);

  if (user) return <Navigate to="/" replace />;

  const doLogin = async (id, pwd, busyKey) => {
    setBusy(busyKey);
    setError(null);
    try {
      const me = await login(id, pwd);
      // After a session expiry, go back to the page the user was on, but only if their role may open it.
      const from = location.state?.from;
      const allowed = MENU.some((m) => m.path === from && m.roles.includes(me.role));
      navigate(allowed ? from : "/", { replace: true });
    } catch (err) {
      setError(err.status === 401 ? fr.auth.error : err.message);
      setBusy(null);
    }
  };

  const onPick = (id) => {
    if (USE_MOCK || DEMO_PASSWORD) return doLogin(id, DEMO_PASSWORD, id);
    setUserId(id);
    setPassword("");
    passwordRef.current?.focus();
  };

  const submit = (e) => {
    e.preventDefault();
    doLogin(userId.trim(), password, "form");
  };

  return (
    <div className="tf-login">
      <LoginPanel />
      <main className="tf-login-form">
      <Paper withBorder p="xl" radius="md" w={560} maw="100%" shadow="sm" className="tf-page-enter">
        <Stack>
          <Group gap="sm" wrap="nowrap">
            <BrandMark size={44} />
            <div>
              <Title order={3} c="satim.7">
                {fr.app.name}
              </Title>
              <Text size="sm" c="dimmed">
                {fr.app.subtitle}
              </Text>
            </div>
          </Group>
          <Badge variant="outline" color="gray" w="fit-content">
            {fr.app.syntheticData}
          </Badge>

          {error && <Alert color="red">{error}</Alert>}

          {demo && (
            <Stack gap="xs">
              <Text fw={600} size="sm">
                {fr.auth.demoAccounts}
              </Text>
              {demo.central.map((a) => (
                <DemoButton key={a.user_id} account={a} onPick={onPick} busy={busy} />
              ))}
              <SimpleGrid cols={{ base: 1, xs: 2 }} spacing="xs" verticalSpacing="xs">
                {demo.perBank.map(({ bank, accounts }) => (
                  <Paper key={bank} withBorder p="xs" radius="sm">
                    <Group justify="space-between" mb={6}>
                      <Badge variant="outline" color="gray">
                        {bank}
                      </Badge>
                    </Group>
                    <Stack gap={6}>
                      {accounts.map((a) => (
                        <DemoButton key={a.user_id} account={a} onPick={onPick} busy={busy} />
                      ))}
                    </Stack>
                  </Paper>
                ))}
              </SimpleGrid>
              <Divider />
            </Stack>
          )}

          <form onSubmit={submit}>
            <Stack gap="sm">
              <TextInput
                label={fr.auth.user}
                value={userId}
                onChange={(e) => setUserId(e.currentTarget.value)}
                placeholder="USR_B01_U01"
                required
              />
              <PasswordInput
                ref={passwordRef}
                label={fr.auth.password}
                value={password}
                onChange={(e) => setPassword(e.currentTarget.value)}
                required={!USE_MOCK}
              />
              <Button type="submit" loading={busy === "form"} disabled={Boolean(busy) && busy !== "form"}>
                {fr.auth.login}
              </Button>
            </Stack>
          </form>

          <Text size="xs" c="dimmed" ta="center">
            {fr.app.syntheticData}
          </Text>
        </Stack>
      </Paper>
      </main>
    </div>
  );
}
