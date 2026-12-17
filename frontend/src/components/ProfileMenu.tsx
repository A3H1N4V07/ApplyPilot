import { useEffect, useRef, useState } from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import { useSignedIn } from "../context";
import { Icon } from "../icons";

/* Avatar in the top-right corner: Profile, Résumé, Templates, Answer memory, Sign out. */
export default function ProfileMenu() {
  const { user, signOut } = useSignedIn();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const location = useLocation();
  const navigate = useNavigate();
  const initial = (user.name || user.email || "").trim().charAt(0).toUpperCase();

  useEffect(() => { setOpen(false); }, [location.pathname]);
  useEffect(() => {
    if (!open) return;
    const outside = (event: MouseEvent) => { if (!box.current?.contains(event.target as Node)) setOpen(false); };
    const escape = (event: KeyboardEvent) => { if (event.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", outside);
    document.addEventListener("keydown", escape);
    return () => { document.removeEventListener("mousedown", outside); document.removeEventListener("keydown", escape); };
  }, [open]);

  const item = (to: string, icon: "user" | "file" | "template", label: string) => (
    <NavLink to={to} role="menuitem" aria-current={location.pathname === to ? "page" : undefined}><Icon name={icon} /> {label}</NavLink>
  );
  return (
    <div className="profile-menu" ref={box}>
      <button type="button" className="avatar-btn" aria-haspopup="menu" aria-expanded={open} aria-label="Account menu" onClick={() => setOpen(!open)}>
        <span className="avatar">{initial || <Icon name="user" size={16} />}</span>
        <span className="avatar-name">{user.name || "Your account"}</span>
        <Icon name="chevron" size={16} />
      </button>
      {open && (
        <div className="menu" role="menu">
          <div className="menu-head"><strong>{user.name || "Your account"}</strong><span>{user.email || "No email saved yet"}</span></div>
          {item("/account/profile", "user", "Profile")}
          {item("/account/resume", "file", "Résumé")}
          {item("/account/templates", "template", "Templates")}
          {item("/account/memory", "file", "Answer memory")}
          <hr />
          <button type="button" role="menuitem" onClick={() => { signOut(); navigate("/"); }}><Icon name="logout" /> Sign out</button>
        </div>
      )}
    </div>
  );
}
