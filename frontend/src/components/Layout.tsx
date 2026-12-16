import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { AGENTS } from "../agents";
import { useApp } from "../context";
import { Icon } from "../icons";
import Logo from "./Logo";
import ProfileMenu from "./ProfileMenu";

function TopBar() {
  const { user } = useApp();
  const location = useLocation();
  const navigate = useNavigate();
  const scrollTo = (id: string) => {
    const go = () => document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });
    if (location.pathname !== "/") { navigate("/"); setTimeout(go, 80); } else go();
  };
  return (
    <header className="topbar">
      <div className="topbar-inner">
        <Link className="brand" to="/"><Logo /><span className="brand-text">Apply<span>Pilot</span></span></Link>
        <nav className="topnav" aria-label="Main">
          {user ? <><Link to="/">Home</Link><Link to="/dashboard">Dashboard</Link></> : <>
            <a href="/" onClick={e => { e.preventDefault(); scrollTo("agents"); }}>Agents</a>
            <a href="/" onClick={e => { e.preventDefault(); scrollTo("how"); }}>How it works</a>
            <a href="/" onClick={e => { e.preventDefault(); scrollTo("trust"); }}>Trust</a>
          </>}
        </nav>
        <div className="topbar-actions">
          {user ? <ProfileMenu /> : <>
            <Link className="btn secondary" to="/login">Sign in</Link>
            <Link className="btn" to="/login">Get started</Link>
          </>}
        </div>
      </div>
    </header>
  );
}

/** Home and login: top bar only. */
export function PublicLayout() {
  return <><TopBar /><Outlet /></>;
}

/** Signed-in pages: top bar, agent sidebar and content. */
export function AppLayout() {
  const { config } = useApp();
  return (
    <>
      <TopBar />
      <nav className="sidebar" aria-label="Agents">
        <span className="nav-caption">WORKSPACE</span>
        <NavLink to="/dashboard" className={({ isActive }) => (isActive ? "active" : "")}><Icon name="home" /> Dashboard</NavLink>
        <span className="nav-caption" style={{ marginTop: 16 }}>AGENTS</span>
        {AGENTS.map(agent => (
          <NavLink key={agent.id} to={agent.path} className={({ isActive }) => `c-${agent.color}${isActive ? " active" : ""}`}>
            <Icon name={agent.icon} /> {agent.short}
          </NavLink>
        ))}
        {config && !config.llm_configured && <p className="sidebar-note notice">AI is not configured on the backend, so only your profile facts are filled.</p>}
      </nav>
      <main className="content"><Outlet /></main>
    </>
  );
}
