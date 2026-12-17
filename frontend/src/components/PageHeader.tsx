import { NavLink } from "react-router-dom";
import { AGENTS } from "../agents";
import { Icon } from "../icons";

/* Wraps an agent page so its accent colour and header are consistent. */
export function AgentPage({ id, description, children }: { id: string; description: string; children: React.ReactNode }) {
  const agent = AGENTS.find(a => a.id === id)!;
  return (
    <div className={`page c-${agent.color}`}>
      <div className="page-header">
        <span className="agent-tile"><Icon name={agent.icon} size={24} /></span>
        <div><span className="eyebrow">{agent.name}</span><h1>{agent.short}</h1><p>{description}</p></div>
      </div>
      {children}
    </div>
  );
}

const TABS = [["/account/profile", "user", "Profile"], ["/account/resume", "file", "Résumé"], ["/account/templates", "template", "Templates"], ["/account/memory", "file", "Answer memory"]] as const;

/* Wraps the account pages and shows their tab switcher. */
export function AccountPage({ title, description, children }: { title: string; description: string; children: React.ReactNode }) {
  return (
    <div className="page c-mint">
      <div className="page-header"><div><span className="eyebrow">Your account</span><h1>{title}</h1><p>{description}</p></div></div>
      <nav className="account-tabs" aria-label="Account">
        {TABS.map(([to, icon, label]) => <NavLink key={to} to={to} className={({ isActive }) => (isActive ? "active" : "")}><Icon name={icon} size={16} /> {label}</NavLink>)}
      </nav>
      {children}
    </div>
  );
}
