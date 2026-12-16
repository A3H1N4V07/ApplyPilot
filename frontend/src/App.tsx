import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { NavLink, Navigate, Route, Routes } from "react-router-dom";
import { api, AuthConfig, message, ResumeInfo, session, User } from "./api";
import Answers from "./pages/Answers";
import Email from "./pages/Email";
import GoogleForms from "./pages/GoogleForms";
import JobApply from "./pages/JobApply";
import Profile from "./pages/Profile";

type AppState = {
  config: AuthConfig;
  user: User;
  setUser: (user: User) => void;
  resume: ResumeInfo | null;
  refreshResume: () => Promise<void>;
};
const AppContext = createContext<AppState | null>(null);
export const useApp = () => useContext(AppContext)!;

const PAGES = [
  ["/jobs", "Job applications"],
  ["/forms", "Google Forms"],
  ["/email", "Email applications"],
  ["/answers", "Answer assistant"],
  ["/profile", "Profile & templates"],
];

function GoogleButton({ clientId, onToken }: { clientId: string; onToken: (credential: string) => void }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const script = document.createElement("script");
    script.src = "https://accounts.google.com/gsi/client";
    script.async = true;
    script.onload = () => {
      const google = (window as any).google;
      google?.accounts?.id?.initialize({ client_id: clientId, callback: (r: { credential: string }) => onToken(r.credential) });
      if (box.current) google?.accounts?.id?.renderButton(box.current, { theme: "filled_black", size: "large", text: "continue_with" });
    };
    document.head.append(script);
    return () => script.remove();
  }, [clientId, onToken]);
  return <div ref={box} />;
}

export default function App() {
  const [config, setConfig] = useState<AuthConfig | null>(null);
  const [user, setUser] = useState<User | null>(null);
  const [resume, setResume] = useState<ResumeInfo | null>(null);
  const [error, setError] = useState("");

  const refreshResume = useCallback(async () => setResume(await api<ResumeInfo>("/v1/resume")), []);

  const finishSignIn = useCallback(async (token: string, signedIn: User) => {
    session.set(token);
    setUser(signedIn);
    await refreshResume();
  }, [refreshResume]);

  const google = useCallback(async (credential: string) => {
    try {
      const result = await api<{ token: string; user: User }>("/v1/auth/google", { method: "POST", json: { credential } });
      await finishSignIn(result.token, result.user);
    } catch (e) { setError(message(e)); }
  }, [finishSignIn]);

  useEffect(() => {
    (async () => {
      try {
        const loaded = await api<AuthConfig>("/v1/auth/config");
        setConfig(loaded);
        if (session.get()) {
          try {
            setUser(await api<User>("/v1/auth/me"));
            await refreshResume();
            return;
          } catch { session.clear(); }
        }
        if (loaded.mode === "local") {
          const result = await api<{ token: string; user: User }>("/v1/auth/local", { method: "POST" });
          await finishSignIn(result.token, result.user);
        }
      } catch (e) { setError(message(e)); }
    })();
    const signedOut = () => { session.clear(); setUser(null); };
    window.addEventListener("applypilot-signed-out", signedOut);
    return () => window.removeEventListener("applypilot-signed-out", signedOut);
  }, [finishSignIn, refreshResume]);

  const header = (
    <header className="app-top">
      <a className="brand" href="#/jobs">Apply<span>Pilot</span></a>
      {user && <span className="top-note">{user.name || "Your workspace"}{config?.mode === "google" ? ` · ${user.email}` : ""}</span>}
      {user && config?.mode === "google" && <button className="secondary" onClick={() => { session.clear(); setUser(null); }}>Sign out</button>}
    </header>
  );

  if (!user || !config) {
    return <>{header}<main className="auth-panel">
      <span className="eyebrow">JOB APPLICATION AGENTS</span>
      <h1>Great applications. Less busywork.</h1>
      <p>Fill job applications and Google Forms from your résumé, send role-based emails, and answer application questions with AI. You review everything before it is sent.</p>
      {error ? <p className="error" role="alert">{error}</p> : !config ? <p role="status">Connecting to the backend…</p> : null}
      {config?.mode === "google" && config.google_client_id && <GoogleButton clientId={config.google_client_id} onToken={google} />}
      {config?.mode === "google" && !config.google_client_id && <p className="error">The server has no GOOGLE_CLIENT_ID configured.</p>}
    </main></>;
  }

  return (
    <AppContext.Provider value={{ config, user, setUser, resume, refreshResume }}>
      {header}
      <nav className="app-sidebar" aria-label="Features">
        <span className="nav-caption">AGENTS</span>
        {PAGES.map(([path, label]) => <NavLink key={path} to={path} className={({ isActive }) => isActive ? "active" : ""}>{label}</NavLink>)}
        {!config.llm_configured && <p className="sidebar-note notice">AI is not configured on the backend. Only profile facts will be filled.</p>}
      </nav>
      <main className="workspace">
        <Routes>
          <Route path="/jobs" element={<JobApply />} />
          <Route path="/forms" element={<GoogleForms />} />
          <Route path="/email" element={<Email />} />
          <Route path="/answers" element={<Answers />} />
          <Route path="/profile" element={<Profile />} />
          <Route path="*" element={<Navigate to={resume?.has_resume ? "/jobs" : "/profile"} replace />} />
        </Routes>
      </main>
    </AppContext.Provider>
  );
}
