import { Link } from "react-router-dom";
import { AgentInfo } from "../agents";
import { Icon } from "../icons";

export default function AgentCard({ agent, to, status }: { agent: AgentInfo; to: string; status?: React.ReactNode }) {
  return (
    <Link to={to} className={`agent-card c-${agent.color}`}>
      <span className="agent-tile"><Icon name={agent.icon} size={24} /></span>
      {status}
      <h3>{agent.name}</h3>
      <p>{agent.blurb}</p>
      <span className="steps">{agent.steps.map(step => <span key={step} className="step">{step}</span>)}</span>
      <span className="go">Open agent <Icon name="arrow" size={16} /></span>
    </Link>
  );
}
