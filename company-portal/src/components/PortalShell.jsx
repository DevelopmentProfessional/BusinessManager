import React, { useEffect, useState } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import Button_App from "../../../Shared/components/buttons/Button_App";

export default function PortalShell({ children }) {
  const navigate = useNavigate();
  const [isDarkMode, setIsDarkMode] = useState(() => localStorage.getItem("cc_theme") === "dark");
  const [settingsOpen, setSettingsOpen] = useState(false);

  useEffect(() => {
    const theme = isDarkMode ? "dark" : "light";
    document.documentElement.setAttribute("data-bs-theme", theme);
    document.body.setAttribute("data-bs-theme", theme);
    document.documentElement.classList.toggle("dark", isDarkMode);
    localStorage.setItem("cc_theme", theme);
  }, [isDarkMode]);

  useEffect(() => {
    if (!settingsOpen) return undefined;
    const closeOnEscape = (event) => {
      if (event.key === "Escape") setSettingsOpen(false);
    };
    document.addEventListener("keydown", closeOnEscape);
    return () => document.removeEventListener("keydown", closeOnEscape);
  }, [settingsOpen]);

  const logout = () => {
    localStorage.removeItem("cc_token");
    navigate("/login", { replace: true });
  };

  return (
    <div className="cc-shell">
      <header className="cc-nav">
        <div className="cc-brand">
          Company Manager
          <small>Protected administration workspace</small>
        </div>
        <nav className="cc-nav-links" aria-label="Company Manager sections">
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
        <div className="cc-nav-actions">
          <Button_App label="Settings" showLabel className="cc-nav-settings" onClick={() => setSettingsOpen(true)} />
          <Button_App label="Sign out" showLabel className="cc-nav-signout" onClick={logout} />
        </div>
      </header>
      {children}
      {settingsOpen && (
        <div className="cc-modal-layer" role="presentation" onMouseDown={(event) => {
          if (event.target === event.currentTarget) setSettingsOpen(false);
        }}>
          <section className="cc-settings-modal" role="dialog" aria-modal="true" aria-labelledby="cc-settings-title">
            <div className="cc-settings-header">
              <h2 id="cc-settings-title">Settings</h2>
              <button type="button" className="cc-modal-close" onClick={() => setSettingsOpen(false)} aria-label="Close settings">
                ×
              </button>
            </div>
            <div className="cc-settings-body">
              <p className="cc-settings-description">Choose the appearance for the Company Manager workspace.</p>
              <label className="cc-theme-toggle">
                <span>Dark mode</span>
                <input
                  type="checkbox"
                  checked={isDarkMode}
                  onChange={(event) => setIsDarkMode(event.target.checked)}
                />
                <span className="cc-toggle-track" aria-hidden="true">
                  <span className="cc-toggle-thumb" />
                </span>
              </label>
            </div>
            <div className="cc-settings-footer">
              <Button_App label="Done" showLabel className="cc-modal-button" onClick={() => setSettingsOpen(false)} />
            </div>
          </section>
        </div>
      )}
    </div>
  );
}
