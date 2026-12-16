import { useState } from "react";
import { api, message } from "../api";
import { useApp } from "../App";
import ResumeCard from "../components/ResumeCard";

type Answer = { question: string; answer: string };

export default function Answers() {
  const { resume } = useApp();
  const [questions, setQuestions] = useState("");
  const [job, setJob] = useState("");
  const [words, setWords] = useState(150);
  const [answers, setAnswers] = useState<Answer[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(-1);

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

  return <>
    <div className="intro"><span className="eyebrow">ANSWER AGENT</span><h1>Answer assistant</h1>
      <p>Paste application questions, one per line. The agent answers each one from your résumé, ready to paste.</p></div>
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
      {item.answer && <button className="secondary" onClick={() => void copy(index)}>{copied === index ? "Copied" : "Copy"}</button>}
    </section>)}
  </>;
}
