// AuthContext — who is logged in: { user: {user_id, role, bank_id, full_name}, login, logout }.
// The token is kept by api/client.js (localStorage). On reload we ask the server who we are (/auth/me),
// so a stale or forged token is dropped at once. FE-2 builds the Login page on top of this.
//
// Reminder: the role is only used to choose what to SHOW. The server checks every request (scope.py).
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api, getToken, LOGOUT_EVENT, setToken } from "../api/client.js";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [ready, setReady] = useState(!getToken()); // nothing to check without a token

  useEffect(() => {
    if (!getToken()) return;
    api
      .me()
      .then(setUser)
      .catch(() => setToken(null))
      .finally(() => setReady(true));
  }, []);

  useEffect(() => {
    const onLogout = () => setUser(null); // fired by client.js on any 401
    window.addEventListener(LOGOUT_EVENT, onLogout);
    return () => window.removeEventListener(LOGOUT_EVENT, onLogout);
  }, []);

  const login = useCallback(async (userId, password) => {
    const res = await api.login(userId, password);
    setToken(res.access_token);
    setUser(res.user);
    return res.user;
  }, []);

  const logout = useCallback(() => {
    setToken(null);
    setUser(null);
  }, []);

  const value = useMemo(() => ({ user, ready, login, logout }), [user, ready, login, logout]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}
