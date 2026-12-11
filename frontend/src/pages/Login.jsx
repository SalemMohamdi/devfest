// Login page — FE-1 version: a plain user_id + password form.
// FE-2 adds one button per demo account (GET /auth/demo-accounts).
import { useState } from "react";
import { Alert, Button, Center, Paper, PasswordInput, Stack, Text, TextInput, Title } from "@mantine/core";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { USE_MOCK } from "../api/client.js";
import { useAuth } from "../auth/AuthContext.jsx";
import { fr } from "../i18n/fr.js";
import { MENU } from "../routes.js";

export default function Login() {
  const { user, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [userId, setUserId] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  if (user) return <Navigate to="/" replace />;

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const me = await login(userId.trim(), password);
      // After a session expiry, go back to the page the user was on, but only if their role may open it.
      const from = location.state?.from;
      const allowed = MENU.some((m) => m.path === from && m.roles.includes(me.role));
      navigate(allowed ? from : "/", { replace: true });
    } catch (err) {
      setError(err.status === 401 ? fr.auth.error : err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Center mih="100vh" bg="gray.0">
      <Paper withBorder shadow="sm" p="xl" radius="md" w={380}>
        <form onSubmit={submit}>
          <Stack>
            <div>
              <Title order={3}>{fr.app.name}</Title>
              <Text size="sm" c="dimmed">
                {fr.app.tagline}
              </Text>
            </div>
            {error && <Alert color="red">{error}</Alert>}
            <TextInput
              label={fr.auth.user}
              value={userId}
              onChange={(e) => setUserId(e.currentTarget.value)}
              placeholder="USR_B01_U01"
              required
              autoFocus
            />
            <PasswordInput
              label={fr.auth.password}
              value={password}
              onChange={(e) => setPassword(e.currentTarget.value)}
              required={!USE_MOCK}
            />
            <Button type="submit" loading={busy}>
              {fr.auth.login}
            </Button>
            <Text size="xs" c="dimmed" ta="center">
              {fr.app.syntheticData}
            </Text>
          </Stack>
        </form>
      </Paper>
    </Center>
  );
}
