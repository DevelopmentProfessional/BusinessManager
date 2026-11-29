import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { fetchJson, getUserFacingError } from "../services/errors";

const normalizeApiBase = (value) => {
  const raw = (value || "/api/v1").trim();
  if (!raw) return "/api/v1";
  if (raw.endsWith("/api/v1")) return raw;
  if (raw.endsWith("/api/v1/")) return raw.slice(0, -1);
  return `${raw.replace(/\/+$/, "")}/api/v1`;
};

const API = `${normalizeApiBase(import.meta.env.VITE_API_URL)}/company-registration`;

function authHeaders() {
  const token = localStorage.getItem("cc_token");
  return token ? { Authorization: token, "X-Company-Creation-Diagnostics": "true" } : {};
}

export default function CompanyLogging() {
  const navigate = useNavigate();
  const [companies, setCompanies] = useState([]);
  const [selectedCompanyId, setSelectedCompanyId] = useState("");
  const [errors, setErrors] = useState([]);
  const [loadingCompanies, setLoadingCompanies] = useState(true);
  const [loadingErrors, setLoadingErrors] = useState(false);
  const [error, setError] = useState(null);

  const logout = () => {
    localStorage.removeItem("cc_token");
    navigate("/login", { replace: true });
  };

  const loadCompanies = async () => {
    setLoadingCompanies(true);
    setError(null);
    try {
      const { data } = await fetchJson(`${API}/companies`, {
        headers: authHeaders(),
        diagnostic: true,
      });
      setCompanies(Array.isArray(data) ? data : []);
      setSelectedCompanyId((current) => current || data?.[0]?.company_id || "");
    } catch (requestError) {
      if (requestError.status === 401) {
        logout();
        return;
      }
      setError(getUserFacingError(requestError, "Failed to load companies").message);
    } finally {
      setLoadingCompanies(false);
    }
  };

  const loadErrors = async (companyId) => {
    if (!companyId) {
      setErrors([]);
      return;
    }

    setLoadingErrors(true);
    setError(null);
    try {
      const { data } = await fetchJson(`${API}/companies/${encodeURIComponent(companyId)}/errors`, {
        headers: authHeaders(),
        diagnostic: true,
      });
      setErrors(Array.isArray(data) ? data : []);
    } catch (requestError) {
      if (requestError.status === 401) {
        logout();
        return;
      }
      setErrors([]);
      setError(getUserFacingError(requestError, "Failed to load company errors").message);
    } finally {
      setLoadingErrors(false);
    }
  };

  useEffect(() => {
    loadCompanies();
  }, []);

  useEffect(() => {
    loadErrors(selectedCompanyId);
  }, [selectedCompanyId]);

  return (
    <main className="cc-logging-page">
      <div className="cc-logging-header">
        <div>
          <h1 className="cc-logging-title">Company Logging</h1>
          <p className="cc-logging-subtitle">
            Review sanitized processing diagnostics for a selected company.
          </p>
        </div>
        <button type="button" className="cc-logging-refresh" onClick={() => loadErrors(selectedCompanyId)} disabled={loadingErrors}>
          {loadingErrors ? "Refreshing..." : "Refresh log"}
        </button>
      </div>

      <div className="cc-logging-toolbar">
        <label htmlFor="company-log-selector" className="sr-only">
          Company
        </label>
        <select
          id="company-log-selector"
          className="cc-logging-select"
          value={selectedCompanyId}
          onChange={(event) => setSelectedCompanyId(event.target.value)}
          disabled={loadingCompanies || companies.length === 0}
        >
          {companies.length === 0 && <option value="">No companies available</option>}
          {companies.map((company) => (
            <option key={company.company_id} value={company.company_id}>
              {company.name} ({company.company_id})
            </option>
          ))}
        </select>
      </div>

      {error && <div className="cc-logging-card cc-logging-empty">{error}</div>}
      {!error && loadingCompanies && <div className="cc-logging-card cc-logging-loading">Loading companies...</div>}
      {!error && !loadingCompanies && loadingErrors && <div className="cc-logging-card cc-logging-loading">Loading error history...</div>}
      {!error && !loadingCompanies && !loadingErrors && errors.length === 0 && (
        <div className="cc-logging-card cc-logging-empty">No recorded processing errors for this company.</div>
      )}
      {!error && !loadingErrors && errors.length > 0 && (
        <section className="cc-logging-card cc-logging-list" aria-label="Company processing errors">
          {errors.map((companyError) => (
            <article key={companyError.id} className="cc-logging-entry">
              <div className="cc-logging-entry-head">
                <span className="cc-logging-message">{companyError.message}</span>
                <code className="cc-logging-code">{companyError.code}</code>
              </div>
              <div className="cc-logging-meta">
                {companyError.operation} · {new Date(companyError.created_at).toLocaleString()}
                {companyError.request_id ? ` · Ref: ${companyError.request_id}` : ""}
              </div>
              {companyError.technical_detail && <pre className="cc-logging-detail">{companyError.technical_detail}</pre>}
              {companyError.solution_url && (
                <a href={companyError.solution_url} target="_blank" rel="noreferrer">
                  Get help
                </a>
              )}
            </article>
          ))}
        </section>
      )}
    </main>
  );
}
