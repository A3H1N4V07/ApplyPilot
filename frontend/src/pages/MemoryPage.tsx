import { useCallback, useEffect, useState } from "react";
import { api, message } from "../api";
import { AccountPage } from "../components/PageHeader";

type Entry = { id: string; question: string; answer: string; context: string; source: string; uses: number; embedded: boolean; created_at: string };
type Hit = { id: string; question: string; answer: string; context: string; how: string; score: number };
const HOW: Record<string, string> = { keywords: "matched by shared words", meaning: "matched by meaning", both: "matched by words and meaning" };

export default function MemoryPage() {
  const [items, setItems] = useState<Entry[]>([]);
  const [probe, setProbe] = useState("");
  const [hits, setHits] = useState<Hit[] | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => { api<Entry[]>("/v1/memory").then(setItems).catch(e => setError(message(e))); }, []);
  useEffect(() => { load(); }, [load]);

  async function forget(id: string) {
    try { await api(`/v1/memory/${id}`, { method: "DELETE" }); load(); } catch (e) { setError(message(e)); }
  }
  async function forgetAll() {
    if (!window.confirm("Forget every saved answer?")) return;
    try { await api("/v1/memory", { method: "DELETE" }); setHits(null); load(); } catch (e) { setError(message(e)); }
  }
  async function test(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setError("");
    try { setHits((await api<{ hits: Hit[] }>("/v1/memory/search", { method: "POST", json: { question: probe } })).hits); }
    catch (err) { setError(message(err)); }
    finally { setBusy(false); }
  }
  return <AccountPage title="Answer memory" description="Answers you approved are kept here. When a new question is similar, the agents start from your earlier wording so you stay consistent.">
    <section>
      <h2>Try a question</h2>
      <form onSubmit={test}>
        <label htmlFor="probe">See which saved answers a new question would find</label>
        <input id="probe" value={probe} onChange={e => setProbe(e.target.value)} placeholder="What motivates you to apply here?" required />
        <p><button type="submit" disabled={busy || !items.length}>{busy ? "Searching…" : "Search memory"}</button></p>
      </form>
      {hits && (hits.length ? hits.map(h => <div key={h.id} className="memory-hit"><strong>{h.question}</strong> <span className="chip">{HOW[h.how] || h.how}</span><p className="answer">{h.answer}</p></div>)
        : <p className="hint">Nothing saved is similar enough, so the agents would write this one from your résumé alone.</p>)}
    </section>
    <section>
      <h2>Saved answers ({items.length})</h2>
      {error && <p className="error" role="alert">{error}</p>}
      {!items.length && <p className="hint">Nothing saved yet. Use “Remember this answer” in the Answer assistant, or leave “Remember my answers” ticked when you finish an application.</p>}
      {items.map(item => <div key={item.id} className="memory-item">
        <h3>{item.question}</h3>
        <p className="answer">{item.answer}</p>
        <p className="hint">{item.context ? `${item.context} · ` : ""}{item.source || "saved"} · {new Date(item.created_at).toLocaleDateString()}{item.embedded ? " · searchable by meaning" : ""}
          {" "}<button type="button" className="secondary" onClick={() => void forget(item.id)}>Forget</button></p>
      </div>)}
      {items.length > 1 && <p><button type="button" className="secondary" onClick={() => void forgetAll()}>Forget everything</button></p>}
    </section>
  </AccountPage>;
}
