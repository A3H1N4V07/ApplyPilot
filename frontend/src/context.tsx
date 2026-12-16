import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { api, AuthConfig, message, ResumeInfo, session, User } from "./api";
import { clearPersisted } from "./persist";

type AppState = {
  loading: boolean;
  error: string;
  config: AuthConfig | null;
  user: User | null;
  setUser: (user: User) => void;
  resume: ResumeInfo | null;
  refreshResume: () => Promise<void>;
  signInGoogle: (credential: string) => Promise<void>;
  signInLocal: () => Promise<void>;
  signOut: () => void;
};
const AppContext = createContext<AppState | null>(null);
export const useApp = () => useContext(AppContext)!;

/** Pages inside RequireAuth always have a user and config. */
export function useSignedIn() {
  const app = useApp();
  return { ...app, user: app.user!, config: app.config! };
}

export function AppProvider({ children }: { children: React.ReactNode }) {
  const [config, setConfig] = useState<AuthConfig | null>(null);
  const [user, setUser] = useState<User | null>(null);
  const [resume, setResume] = useState<ResumeInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const refreshResume = useCallback(async () => setResume(await api<ResumeInfo>("/v1/resume")), []);

  const finish = useCallback(async (token: string, signedIn: User) => {
    session.set(token);
    setUser(signedIn);
    await refreshResume();
  }, [refreshResume]);

  const signInGoogle = useCallback(async (credential: string) => {
    const result = await api<{ token: string; user: User }>("/v1/auth/google", { method: "POST", json: { credential } });
    await finish(result.token, result.user);
  }, [finish]);

  const signInLocal = useCallback(async () => {
    const result = await api<{ token: string; user: User }>("/v1/auth/local", { method: "POST" });
    await finish(result.token, result.user);
  }, [finish]);

  const signOut = useCallback(() => {
    session.clear();
    clearPersisted();
    setUser(null);
    setResume(null);
  }, []);

  useEffect(() => {
    (async () => {
      try {
        setConfig(await api<AuthConfig>("/v1/auth/config"));
        if (session.get()) {
          try {
            setUser(await api<User>("/v1/auth/me"));
            await refreshResume();
          } catch { session.clear(); }
        }
      } catch (e) { setError(message(e)); }
      finally { setLoading(false); }
    })();
    const signedOut = () => { session.clear(); clearPersisted(); setUser(null); };
    window.addEventListener("applypilot-signed-out", signedOut);
    return () => window.removeEventListener("applypilot-signed-out", signedOut);
  }, [refreshResume]);

  const value = useMemo(() => ({ loading, error, config, user, setUser, resume, refreshResume, signInGoogle, signInLocal, signOut }),
    [loading, error, config, user, resume, refreshResume, signInGoogle, signInLocal, signOut]);
  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}

/** Sends visitors to the login page, remembering where they were going. */
export function RequireAuth({ children }: { children: React.ReactNode }) {
  const { loading, user, config, error } = useApp();
  const location = useLocation();
  if (loading) return <div className="center-note" role="status"><span className="spinner" /> Loading your workspace…</div>;
  if (error && !config) return <div className="center-note error" role="alert">{error}</div>;
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  return <>{children}</>;
}
