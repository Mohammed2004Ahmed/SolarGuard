import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { login as apiLogin, fetchMe } from "../api/auth.js";
import { onUnauthorized } from "../api/client.js";
import { clearSession, loadSession, saveSession, updateSessionUser } from "../utils/session.js";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const navigate = useNavigate();
  const [session, setSession] = useState(() => loadSession());

  const logout = useCallback(() => {
    clearSession();
    setSession(null);
    navigate("/login", { replace: true });
  }, [navigate]);

  // Any 401 from an authenticated request clears the session and returns to Login (spec §8).
  useEffect(() => {
    onUnauthorized(() => {
      setSession(null);
      navigate("/login", { replace: true });
    });
    return () => onUnauthorized(() => {});
  }, [navigate]);

  // Expire the session in the open tab when its 8 hours are over.
  useEffect(() => {
    if (!session) return undefined;
    const ms = Date.parse(session.expiresAt) - Date.now();
    const timer = setTimeout(logout, Math.max(0, Math.min(ms, 2 ** 31 - 1)));
    return () => clearTimeout(timer);
  }, [session, logout]);

  const login = useCallback(async (email, password) => {
    const res = await apiLogin(email.trim(), password);
    const next = { token: res.access_token, expiresAt: res.expires_at, user: res.user };
    saveSession(next);
    setSession(next);
    return next;
  }, []);

  // Refresh the user shown in the Top Bar from the backend ("who am I").
  const refreshUser = useCallback(async () => {
    const user = await fetchMe();
    updateSessionUser(user);
    setSession((s) => (s ? { ...s, user } : s));
    return user;
  }, []);

  const value = useMemo(
    () => ({ session, user: session?.user ?? null, isAuthenticated: !!session, login, logout, refreshUser }),
    [session, login, logout, refreshUser],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
