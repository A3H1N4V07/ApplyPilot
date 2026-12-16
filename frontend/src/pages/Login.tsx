import { useState } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { message } from "../api";
import GoogleButton from "../components/GoogleButton";
import Logo from "../components/Logo";
import { useApp } from "../context";
import { Icon } from "../icons";

export default function Login() {
  const { loading, config, user, error, signInGoogle, signInLocal } = useApp();
  const location = useLocation();
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const target = (location.state as { from?: string } | null)?.from || "/dashboard";

  if (user) return <Navigate to={target} replace />;
  const attempt = async (task: () => Promise<void>) => {
    setBusy(true); setProblem("");
    try { await task(); } catch (e) { setProblem(message(e)); } finally { setBusy(false); }
  };

  return (
    <main className="login">
      <div className="login-card">
        <Logo />
        <h1>Sign in to ApplyPilot</h1>
        <p>{target !== "/dashboard" ? "Sign in to continue to that page." : "Your agents are waiting."}</p>
        {loading && <p role="status"><span className="spinner" /> Connecting…</p>}
        {error && !config && <p className="error" role="alert">{error}</p>}
        {config?.mode === "google" && config.google_client_id && (
          busy ? <p role="status"><span className="spinner" /> Signing in…</p>
            : <GoogleButton clientId={config.google_client_id} onCredential={credential => void attempt(() => signInGoogle(credential))} />
        )}
        {config?.mode === "google" && !config.google_client_id && <p className="error">This server has no GOOGLE_CLIENT_ID configured.</p>}
        {config?.mode === "local" && (
          <div className="setup-box">
            <p><strong>Local workspace.</strong> Google sign-in is not set up on this computer, so ApplyPilot will use a private workspace stored here.</p>
            <button disabled={busy} onClick={() => void attempt(signInLocal)}>{busy ? "Starting…" : "Start local workspace"}</button>
            <p className="hint" style={{ marginTop: 10 }}>To use Google sign-in locally, set GOOGLE_CLIENT_ID in backend/.env.</p>
          </div>
        )}
        {problem && <p className="error" role="alert">{problem}</p>}
        <ul>
          <li><Icon name="check" size={16} /> Your résumé and templates stay on your account</li>
          <li><Icon name="check" size={16} /> Google Forms open in the account you sign in with</li>
          <li><Icon name="check" size={16} /> Nothing is sent without your review</li>
        </ul>
      </div>
    </main>
  );
}
