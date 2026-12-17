import { Link } from "react-router-dom";
import { AGENTS, NEEDS_LABEL } from "../agents";
import AgentCard from "../components/AgentCard";
import AskAgents from "../components/AskAgents";
import { useSignedIn } from "../context";
import { useExtensionInstalled } from "../extension";

export default function Dashboard() {
  const { user, config, resume } = useSignedIn();
  const extensionFound = useExtensionInstalled();
  const ready: Record<string, boolean> = {
    resume: !!resume?.has_resume, ai: config.llm_configured, extension: !!extensionFound, gmail: config.gmail_configured,
  };
  return (
    <div className="page c-mint">
      <div className="page-header">
        <div>
          <span className="eyebrow">Dashboard</span>
          <h1>Welcome{user.name ? `, ${user.name.split(" ")[0]}` : ""}</h1>
          <p>Pick an agent to get started. Each one shows what it still needs.</p>
        </div>
      </div>
      {!resume?.has_resume && <p className="notice">Start by <Link to="/account/resume">uploading your résumé</Link>. Every agent uses it.</p>}
      {resume?.has_resume && <AskAgents />}
      <div className="agent-grid">
        {AGENTS.map(agent => {
          const missing = agent.needs.filter(need => !ready[need] && !(need === "extension" && extensionFound === null));
          return <AgentCard key={agent.id} agent={agent} to={agent.path}
            status={<span className={"status-pill" + (missing.length ? " todo" : "")}>{missing.length ? `Needs: ${missing.map(n => NEEDS_LABEL[n]).join(", ")}` : "Ready"}</span>} />;
        })}
      </div>
    </div>
  );
}
