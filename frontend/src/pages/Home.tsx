import { Link } from "react-router-dom";
import { AGENTS } from "../agents";
import AgentCard from "../components/AgentCard";
import AgentGraph from "../components/AgentGraph";
import { useApp } from "../context";
import { Icon } from "../icons";

export default function Home() {
  const { user } = useApp();
  const start = user ? "/dashboard" : "/login";
  return (
    <div className="landing">
      <section className="hero">
        <div className="wrap hero-grid">
          <div>
            <span className="pill"><span className="live" /> Four agents. One résumé. You approve.</span>
            <h1>Apply everywhere, <span className="grad">without the busywork.</span></h1>
            <p className="lead">ApplyPilot is a team of AI agents that fill job applications, complete Google Forms, send role-based emails and answer application questions, all from your résumé.</p>
            <div className="hero-actions">
              <Link className="btn lg" to={start}>{user ? "Open dashboard" : "Continue with Google"} <Icon name="arrow" size={16} /></Link>
              <a className="btn secondary lg" href="#how" onClick={e => { e.preventDefault(); document.getElementById("how")?.scrollIntoView({ behavior: "smooth" }); }}>See how it works</a>
            </div>
            <p className="hero-note">Free to use. Nothing is sent or submitted until you review it.</p>
          </div>
          <AgentGraph />
        </div>
      </section>

      <section className="band alt" id="agents">
        <div className="wrap">
          <div className="section-head"><span className="eyebrow">THE AGENTS</span><h2>Each agent does one job well</h2><p>They all share your résumé and profile, so you set things up once.</p></div>
          <div className="agent-grid four">{AGENTS.map(agent => <AgentCard key={agent.id} agent={agent} to={start} />)}</div>
        </div>
      </section>

      <section className="band" id="how">
        <div className="wrap">
          <div className="section-head"><span className="eyebrow">HOW IT WORKS</span><h2>From résumé to submitted in four steps</h2></div>
          <div className="flow">
            <div className="flow-step"><h3>Upload your résumé</h3><p>ApplyPilot reads your details, education and skills once.</p></div>
            <div className="flow-step"><h3>Pick an agent</h3><p>Paste a job link, a Google Form link, a recruiter's email or your questions.</p></div>
            <div className="flow-step"><h3>Review the draft</h3><p>Every answer shows where it came from: your profile, your résumé or an AI draft.</p></div>
            <div className="flow-step"><h3>Approve once</h3><p>One click fills, submits or sends. Sensitive questions are always left for you.</p></div>
          </div>
        </div>
      </section>

      <section className="band alt" id="trust">
        <div className="wrap">
          <div className="section-head"><span className="eyebrow">BUILT TO BE TRUSTED</span><h2>You stay in control</h2></div>
          <div className="trust">
            <div className="trust-item"><Icon name="shield" size={22} /><div><h3>Review before anything is sent</h3><p>Forms are filled and emails are sent only after you approve the exact content.</p></div></div>
            <div className="trust-item"><Icon name="check" size={22} /><div><h3>Answers grounded in your résumé</h3><p>Exact facts like your name, phone and GPA come straight from your profile, not from AI guesses.</p></div></div>
            <div className="trust-item"><Icon name="user" size={22} /><div><h3>Sensitive questions stay yours</h3><p>Salary, visa status, gender and disability questions are never answered automatically.</p></div></div>
            <div className="trust-item"><Icon name="puzzle" size={22} /><div><h3>Runs in your own browser</h3><p>The extension works in your signed-in tabs, so applications come from you, not a bot account.</p></div></div>
          </div>
        </div>
      </section>

      <section className="band">
        <div className="cta-band">
          <h2>Ready to send your next application?</h2>
          <p>Sign in with Google and upload your résumé to get started.</p>
          <Link className="btn lg" to={start}>{user ? "Open dashboard" : "Get started"} <Icon name="arrow" size={16} /></Link>
        </div>
      </section>
      <footer className="footer">ApplyPilot · An open-source multi-agent job application assistant</footer>
    </div>
  );
}
