import { useState } from "react";
import { api, message } from "../api";
import { useApp } from "../context";
import { AgentPage } from "../components/PageHeader";
import ResumeCard from "../components/ResumeCard";
import { remember } from "../memory";

type Answer = { question: string; answer: string; sources?: string[]; placeholders?: string[]; confidence?: string; memory?: { question: string; context: string } | null };
const CONFIDENCE: Record<string, string> = { high: "Backed by your résumé", medium: "Partly backed", low: "Check this one" };

export default function Answers() {
  const { resume } = useApp();
  const [questions, setQuestions] = useState("");
  const [job, setJob] = useState("");
  const [words, setWords] = useState(150);
  const [answers, setAnswers] = useState<Answer[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(-1);
  const [kept, setKept] = useState<Record<number, string>>({});

  async function generate(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setError(""); setAnswers([]);
    try {
      const list = questions.split("\n").map(q => q.trim()).filter(Boolean);
      const result = await api<{ answers: Answer[] }>("/v1/answers", { method: "POST", json: { questions: list, job_description: job, max_words: words } });
      setAnswers(result.answers);
    } catch (err) { setError(message(err)); }
    finally { setBusy(false); }
  }
  async function copy(index: number) {
    await navigator.clipboard.writeText(answers[index].answer);
    setCopied(index); setTimeout(() => setCopied(-1), 1500);
  }

  async function keep(index: number) {
    const saved = await remember([{ question: answers[index].question, answer: answers[index].answer, context: "Answer assistant", source: "answers" }]);
    setKept(old => ({ ...old, [index]: saved ? "Remembered" : "Not saved (finish any [placeholders] first)" }));
  }

  return <AgentPage id="answers" description="Paste application questions. The agent reads your résumé and writes a ready-to-paste answer to each one.">
    <section>
      <ResumeCard compact />
      <form onSubmit={generate}>
        <label htmlFor="questions">Questions (one per line, up to 15)</label>
        <textarea id="questions" rows={6} value={questions} onChange={e => setQuestions(e.target.value)} required
          placeholder={"Why do you want to join our team?\nDescribe a challenging project you worked on."} />
        <label htmlFor="job">Job description (optional, improves the answers)</label>
        <textarea id="job" rows={4} value={job} onChange={e => setJob(e.target.value)} />
        <label htmlFor="words">Maximum words per answer: {words}</label>
        <input id="words" type="range" min={30} max={400} step={10} value={words} onChange={e => setWords(Number(e.target.value))} />
        <p><button type="submit" disabled={busy || !resume?.has_resume}>{busy ? "Writing answers…" : "Get answers"}</button></p>
      </form>
      {error && <p className="error" role="alert">{error}</p>}
    </section>
    {answers.map((item, index) => <section key={index}>
      <h3>{item.question}</h3>
      <p className="answer">{item.answer || <em>No answer returned. Try again.</em>}</p>
      {item.answer && <p className="hint"><span className={"chip conf-" + (item.confidence || "low")}>{CONFIDENCE[item.confidence || "low"]}</span>
        {item.placeholders?.length ? <> Fill in before sending: {item.placeholders.join(", ")}</> : null}</p>}
      {!!item.sources?.length && <details className="source"><summary>Why this answer</summary><ul>{item.sources.map(q => <li key={q}><q>{q}</q></li>)}</ul></details>}
      {item.memory && <p className="hint">Started from your earlier answer to “{item.memory.question}”.</p>}
      {item.answer && <p><button className="secondary" onClick={() => void copy(index)}>{copied === index ? "Copied" : "Copy"}</button>{" "}
        <button className="secondary" onClick={() => void keep(index)}>Remember this answer</button> <span className="hint">{kept[index]}</span></p>}
    </section>)}
  </AgentPage>;
}
