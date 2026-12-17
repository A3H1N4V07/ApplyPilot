import { useCallback, useEffect, useState } from "react";
import { API, api, message } from "../api";

type Token = { id: string; name: string; created_at: string; last_used_at: string | null };

/* Create and revoke tokens for MCP clients (Claude Desktop and others). A token is shown once. */
export default function McpConnect() {
  const [tokens, setTokens] = useState<Token[]>([]);
  const [name, setName] = useState("Claude Desktop");
  const [fresh, setFresh] = useState("");
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);
  const load = useCallback(() => { api<Token[]>("/v1/tokens").then(setTokens).catch(e => setError(message(e))); }, []);
  useEffect(() => { load(); }, [load]);

  async function create(e: React.FormEvent) {
    e.preventDefault(); setError(""); setCopied(false);
    try { setFresh((await api<{ token: string }>("/v1/tokens", { method: "POST", json: { name } })).token); load(); }
    catch (err) { setError(message(err)); }
  }
  async function revoke(id: string) {
    try { await api(`/v1/tokens/${id}`, { method: "DELETE" }); setFresh(""); load(); } catch (e) { setError(message(e)); }
  }
  const config = JSON.stringify({ mcpServers: { applypilot: {
    command: "python", args: ["<path to ApplyPilot>/mcp_server/server.py"], env: { APPLYPILOT_URL: API, APPLYPILOT_TOKEN: fresh || "<your token>" },
  } } }, null, 2);

  return <section>
    <h2>Use ApplyPilot from an AI app (MCP)</h2>
    <p className="hint">Connect Claude Desktop or another MCP client so you can say “draft an email to hr@acme.com for the Backend role at Acme” from there. The client can prepare drafts and answers only. It can never send an email, submit a form, save or delete anything.</p>
    <form onSubmit={create}>
      <label htmlFor="token-name">Name for this connection</label>
      <input id="token-name" value={name} onChange={e => setName(e.target.value)} maxLength={80} required />
      <p><button type="submit">Create a token</button></p>
    </form>
    {error && <p className="error" role="alert">{error}</p>}
    {fresh && <div className="notice-box">
      <p><strong>Copy this config now.</strong> The token is shown only once; ApplyPilot keeps just a fingerprint of it.</p>
      <pre className="draft">{config}</pre>
      <p><button type="button" className="secondary" onClick={() => { void navigator.clipboard.writeText(config); setCopied(true); }}>{copied ? "Copied" : "Copy config"}</button>
        {" "}<span className="hint">Add it to the client's MCP settings (for Claude Desktop: claude_desktop_config.json), then restart the client. First run <code>pip install -r mcp_server/requirements.txt</code>.</span></p>
    </div>}
    {tokens.length > 0 && <div>
      <h3>Your tokens</h3>
      {tokens.map(t => <p key={t.id} className="memory-item">
        <strong>{t.name}</strong> <span className="hint">created {new Date(t.created_at).toLocaleDateString()} · {t.last_used_at ? `last used ${new Date(t.last_used_at).toLocaleString()}` : "never used"}</span>{" "}
        <button type="button" className="secondary" onClick={() => void revoke(t.id)}>Revoke</button></p>)}
    </div>}
  </section>;
}
