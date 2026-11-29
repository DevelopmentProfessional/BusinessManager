import React from "react";
import { NavLink, useNavigate } from "react-router-dom";

export default function PortalShell({ children }) {
  const navigate = useNavigate();

  const logout = () => {
    localStorage.removeItem("cc_token");
    navigate("/login", { replace: true });
  };

  return (
    <div className="cc-shell">
      <header className="cc-nav">
        <div className="cc-brand">
          Company Creation Portal
          <small>Protected administration workspace</small>
        </div>
        <nav className="cc-nav-links" aria-label="Company Creation sections">
          <NavLink
            to="/"
            end
            className={({ isActive }) => `cc-nav-link${isActive ? " active" : ""}`}
          >
            Company Management
          </NavLink>
          <NavLink
            to="/logs"
            className={({ isActive }) => `cc-nav-link${isActive ? " active" : ""}`}
          >
            Company Logging
          </NavLink>
        </nav>
        <button type="button" className="cc-nav-signout" onClick={logout}>
          Sign out
        </button>
      </header>
      {children}
    </div>
  );
}
