// credentials are checked locally — no API needed for login
import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import { fetchJson, getUserFacingError } from "../services/errors";
import Field_Floating from "../../../Shared/components/fields/Field_Floating";
import InputText from "../../../Shared/components/Inputs/InputText";
import Button_App from "../../../Shared/components/buttons/Button_App";

const normalizeApiBase = (value) => {
  const raw = (value || "/api/v1").trim();
  if (!raw) return "/api/v1";
  if (raw.endsWith("/api/v1")) return raw;
  if (raw.endsWith("/api/v1/")) return raw.slice(0, -1);
  return `${raw.replace(/\/+$/, "")}/api/v1`;
};

const API = `${normalizeApiBase(import.meta.env.VITE_API_URL)}/company-registration`;

export default function Login() {
  const navigate = useNavigate();
  const [form, setForm] = useState({ username: "", password: "" });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [errorInfo, setErrorInfo] = useState(null);

  const set = (e) => setForm((p) => ({ ...p, [e.target.name]: e.target.value }));

  const submit = (e) => {
    e.preventDefault();
    setError(null);
    setErrorInfo(null);
    setLoading(true);

    const username = form.username.trim();
    const basicToken = btoa(`${username}:${form.password}`);

    fetchJson(`${API}/companies`, {
      headers: { Authorization: `Basic ${basicToken}` },
    })
      .then(() => {
        localStorage.setItem("cc_token", `Basic ${basicToken}`);
        navigate("/");
      })
      .catch((err) => {
        const userFacing = getUserFacingError(err, "Unable to sign in right now.");
        setError(userFacing.message);
        setErrorInfo(userFacing);
      })
      .finally(() => {
        setLoading(false);
      });
  };

  return (
    <div className="cc-login-page">
      <div className="cc-login-card">
        <h1 className="cc-login-title">Company Manager</h1>
        <p className="cc-login-subtitle">Sign in to manage companies and registrations.</p>

        {error && (
          <div className="cc-login-error">
            {error}
            {errorInfo?.requestId && <div className="cc-login-reference">Reference: {errorInfo.requestId}</div>}
            {errorInfo?.solutionUrl && (
              <a href={errorInfo.solutionUrl} target="_blank" rel="noreferrer" className="cc-login-help">
                Get help
              </a>
            )}
          </div>
        )}

        <form onSubmit={submit}>
          <div className="cc-login-field">
            <Field_Floating id="company-manager-username" label="Username" className="cc-login-floating">
              <InputText name="username" value={form.username} onChange={set} required autoComplete="username" disabled={loading} className="cc-login-input" />
            </Field_Floating>
          </div>
          <div className="cc-login-field">
            <Field_Floating id="company-manager-password" label="Password" className="cc-login-floating">
              <InputText type="password" name="password" value={form.password} onChange={set} required autoComplete="current-password" disabled={loading} className="cc-login-input" />
            </Field_Floating>
          </div>
          <Button_App
            type="submit"
            label={loading ? "Signing in..." : "Sign In"}
            showLabel
            className="cc-login-submit"
            disabled={loading}
          />
        </form>
      </div>
    </div>
  );
}
