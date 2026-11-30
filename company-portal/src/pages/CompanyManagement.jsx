import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { fetchJson, getUserFacingError } from "../services/errors";
import Field_Floating from "../../../Shared/components/fields/Field_Floating";
import InputText from "../../../Shared/components/Inputs/InputText";
import InputCheckbox from "../../../Shared/components/Inputs/InputCheckbox";

const normalizeApiBase = (value) => {
  const raw = (value || "/api/v1").trim();
  if (!raw) return "/api/v1";
  if (raw.endsWith("/api/v1")) return raw;
  if (raw.endsWith("/api/v1/")) return raw.slice(0, -1);
  return `${raw.replace(/\/+$/, "")}/api/v1`;
};

const API = `${normalizeApiBase(import.meta.env.VITE_API_URL)}/company-registration`;

const STATUS_COLORS = {
  pending: { bg: "#fef3c7", color: "#92400e", border: "#fde68a", label: "Pending" },
  approved: { bg: "#dcfce7", color: "#166534", border: "#bbf7d0", label: "Approved" },
  denied: { bg: "#fee2e2", color: "#991b1b", border: "#fca5a5", label: "Denied" },
};

const BUSINESS_CATEGORIES = [
  { value: "salon_spa", label: "Salon / Beauty / Spa", icon: "✂️" },
  { value: "consulting", label: "Consulting / Professional Services", icon: "💼" },
  { value: "retail", label: "Retail / Store / Inventory", icon: "🛍️" },
  { value: "healthcare", label: "Healthcare / Wellness", icon: "🩺" },
  { value: "general", label: "General / Other", icon: "🏢" },
];

const SUBSCRIPTION_FEATURES = [
  { value: "basic", label: "Basic (Profile, Employees)" },
  { value: "reporting", label: "Reporting and Analytics (Reports)" },
  { value: "inventory_management", label: "Inventory Management (Inventory)" },
  { value: "client_management", label: "Client Management (Clients / Client Portal)" },
  { value: "document_management", label: "Document Management (Documents)" },
  { value: "pos_transactions", label: "POS Transactions (Sales / Products / Services)" },
  { value: "scheduling", label: "Scheduling (Schedule)" },
];

const getCategoryMeta = (val) => {
  return (
    BUSINESS_CATEGORIES.find((b) => b.value === val) || {
      value: val || "general",
      label: val ? val.charAt(0).toUpperCase() + val.slice(1).replace(/_/g, " ") : "General / Other",
      icon: "🏢",
    }
  );
};

function authHeaders() {
  const token = localStorage.getItem("cc_token");
  return token ? { Authorization: token } : {};
}

function FloatingField({ id, label, style, wrapperStyle, ...props }) {
  return (
    <Field_Floating id={id} label={label} className="cc-form-floating" style={wrapperStyle}>
      <InputText className="cc-form-input" style={style} {...props} />
    </Field_Floating>
  );
}

export default function CompanyManagement() {
  const navigate = useNavigate();
  const [companies, setCompanies] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [createForm, setCreateForm] = useState({
    company_id: "",
    company_name: "",
    company_email: "",
    company_phone: "",
    company_address: "",
    business_category: "salon_spa",
    admin_first_name: "Admin",
    admin_last_name: "User",
    admin_username: "",
    admin_email: "",
    admin_password: "",
    admin_password_confirm: "",
  });
  const [modalCategory, setModalCategory] = useState("salon_spa");
  const [creatingCompany, setCreatingCompany] = useState(false);
  const [createError, setCreateError] = useState("");
  const [createModalOpen, setCreateModalOpen] = useState(false);
  const [selected, setSelected] = useState(null);
  const [notes, setNotes] = useState("");
  const [saving, setSaving] = useState(false);
  const [toast, setToast] = useState(null);
  const [filter, setFilter] = useState("all");
  const [companyUsers, setCompanyUsers] = useState([]);
  const [usersLoading, setUsersLoading] = useState(false);
  const [editingUser, setEditingUser] = useState(null);
  const [credentialSaving, setCredentialSaving] = useState(false);
  const [subscriptionPlan, setSubscriptionPlan] = useState("none");
  const [subscriptionFeatures, setSubscriptionFeatures] = useState([]);
  const [subscriptionSaving, setSubscriptionSaving] = useState(false);
  const [credentialForm, setCredentialForm] = useState({
    username: "",
    password: "",
    force_password_reset: false,
  });
  const [editingCompanyId, setEditingCompanyId] = useState("");
  const [editDraft, setEditDraft] = useState({});
  const [editSaving, setEditSaving] = useState(false);

  const logout = () => {
    localStorage.removeItem("cc_token");
    navigate("/login");
  };

  const setCreateField = (field, value) => {
    setCreateForm((prev) => ({ ...prev, [field]: value }));
  };

  const resetCreateForm = () => {
    setCreateForm({
      company_id: "",
      company_name: "",
      company_email: "",
      company_phone: "",
      company_address: "",
      business_category: "salon_spa",
      admin_first_name: "Admin",
      admin_last_name: "User",
      admin_username: "",
      admin_email: "",
      admin_password: "",
      admin_password_confirm: "",
    });
  };

  const createCompany = async () => {
    setCreateError("");

    if (createForm.admin_password !== createForm.admin_password_confirm) {
      setCreateError("Passwords do not match.");
      return;
    }
    if (createForm.admin_password.trim().length < 6) {
      setCreateError("Password must be at least 6 characters.");
      return;
    }

    const payload = {
      company_id: createForm.company_id.trim().toUpperCase(),
      company_name: createForm.company_name.trim(),
      company_email: createForm.company_email.trim() || null,
      company_phone: createForm.company_phone.trim() || null,
      company_address: createForm.company_address.trim() || null,
      business_category: createForm.business_category || "salon_spa",
      admin_first_name: createForm.admin_first_name.trim() || "Admin",
      admin_last_name: createForm.admin_last_name.trim() || "User",
      admin_username: createForm.admin_username.trim(),
      admin_email: createForm.admin_email.trim() || null,
      admin_password: createForm.admin_password,
    };

    if (!payload.company_id || !payload.company_name || !payload.admin_username || !payload.admin_password) {
      setCreateError("Company ID, Company Name, Username, and Password are required.");
      return;
    }

    setCreatingCompany(true);
    try {
      const { data } = await fetchJson(`${API}/register`, {
        method: "POST",
        headers: { "Content-Type": "application/json", ...authHeaders(), "X-Company-Creation-Diagnostics": "true" },
        body: JSON.stringify(payload),
        diagnostic: true,
      });
      showToast(`Created ${data.company_id}. It is pending approval.`, "success");
      resetCreateForm();
      setCreateModalOpen(false);
      await load();
    } catch (e) {
      setCreateError(getUserFacingError(e, "Failed to create company").message);
    } finally {
      setCreatingCompany(false);
    }
  };

  const seedTemplatesForExistingCompanies = async () => {
    try {
      const { data } = await fetchJson(`${API}/templates/backfill`, {
        method: "POST",
        headers: authHeaders(),
        diagnostic: true,
      });
      const seededCount = data?.seeded_companies ? Object.keys(data.seeded_companies).length : 0;
      showToast(seededCount ? `Seeded templates for ${seededCount} companies.` : "Templates already existed for all companies.", "success");
    } catch (e) {
      if (e.status === 401) logout();
      else showToast(getUserFacingError(e, "Failed to backfill templates").message, "error");
    }
  };

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const { data } = await fetchJson(`${API}/companies`, { headers: authHeaders(), diagnostic: true });
      setCompanies(data);
    } catch (e) {
      if (e.status === 401) {
        logout();
        return;
      }
      setError(getUserFacingError(e, "Failed to load companies").message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const loadCompanyUsers = async (companyId) => {
    setUsersLoading(true);
    try {
      const { data } = await fetchJson(`${API}/companies/${encodeURIComponent(companyId)}/users`, {
        headers: authHeaders(),
        diagnostic: true,
      });
      setCompanyUsers(Array.isArray(data) ? data : []);
    } catch (e) {
      if (e.status === 401) logout();
      else showToast(getUserFacingError(e, "Failed to load company users").message, "error");
      setCompanyUsers([]);
    } finally {
      setUsersLoading(false);
    }
  };

  const openReview = async (company) => {
    setSelected(company);
    beginCompanyEdit(company);
    setNotes(company.registration_notes || "");
    setModalCategory(company.business_category || "salon_spa");
    setSubscriptionPlan(company.subscription_plan || "none");
    setSubscriptionFeatures(Array.isArray(company.subscription_features) ? company.subscription_features : []);
    setEditingUser(null);
    setCredentialForm({ username: "", password: "", force_password_reset: false });
    await loadCompanyUsers(company.company_id);
  };

  const closeReview = () => {
    setSelected(null);
    setNotes("");
    setModalCategory("salon_spa");
    setCompanyUsers([]);
    setEditingUser(null);
    setCredentialForm({ username: "", password: "", force_password_reset: false });
  };

  const openCredentialEditor = (user) => {
    setEditingUser(user);
    setCredentialForm({
      username: user.username || "",
      password: "",
      force_password_reset: Boolean(user.force_password_reset),
    });
  };

  const cancelCredentialEditor = () => {
    setEditingUser(null);
    setCredentialForm({ username: "", password: "", force_password_reset: false });
  };

  const saveCredentials = async () => {
    if (!selected || !editingUser) return;

    const nextUsername = credentialForm.username.trim();
    const nextPassword = credentialForm.password.trim();

    if (!nextUsername) {
      showToast("Username is required.", "error");
      return;
    }
    if (nextPassword && nextPassword.length < 6) {
      showToast("Password must be at least 6 characters.", "error");
      return;
    }

    const payload = {
      username: nextUsername,
      force_password_reset: credentialForm.force_password_reset,
    };
    if (nextPassword) {
      payload.password = nextPassword;
    }

    setCredentialSaving(true);
    try {
      const { data } = await fetchJson(`${API}/companies/${encodeURIComponent(selected.company_id)}/users/${encodeURIComponent(editingUser.id)}/credentials`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json", ...authHeaders() },
        body: JSON.stringify(payload),
        diagnostic: true,
      });

      showToast(`Updated credentials for ${nextUsername}.`, "success");
      await loadCompanyUsers(selected.company_id);
      cancelCredentialEditor();
    } catch (e) {
      if (e.status === 401) logout();
      else showToast(getUserFacingError(e, "Failed to update credentials").message, "error");
    } finally {
      setCredentialSaving(false);
    }
  };

  const updateStatus = async (status) => {
    if (!selected) return;
    setSaving(true);
    try {
      const { data } = await fetchJson(`${API}/companies/${selected.company_id}/status`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json", ...authHeaders() },
        body: JSON.stringify({ status, notes, business_category: modalCategory }),
        diagnostic: true,
      });
      showToast(data.message || `"${selected.company_id}" ${status}.`, status === "approved" ? "success" : "warn");
      closeReview();
      load();
    } catch (e) {
      if (e.status === 401) logout();
      else showToast(getUserFacingError(e, "Failed to update company").message, "error");
    } finally {
      setSaving(false);
    }
  };

  const saveSubscription = async () => {
    if (!selected) return;
    setSubscriptionSaving(true);
    try {
      await fetchJson(`${API}/companies/${encodeURIComponent(selected.company_id)}/subscription`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json", ...authHeaders() },
        body: JSON.stringify({
          subscription_plan: subscriptionPlan,
          subscription_features: subscriptionFeatures,
          client_portal_enabled: subscriptionFeatures.includes("client_management"),
        }),
        diagnostic: true,
      });
      showToast(`Updated subscription options for ${selected.company_id}.`, "success");
      await load();
    } catch (e) {
      if (e.status === 401) logout();
      else showToast(getUserFacingError(e, "Failed to update subscription options").message, "error");
    } finally {
      setSubscriptionSaving(false);
    }
  };

  const showToast = (msg, type = "success") => {
    setToast({ msg, type });
    setTimeout(() => setToast(null), 3500);
  };

  const beginCompanyEdit = (company) => {
    setEditingCompanyId(company.company_id);
    setEditDraft({
      name: company.name || "",
      company_email: company.company_email || "",
      company_phone: company.company_phone || "",
      company_address: company.company_address || "",
      business_category: company.business_category || "general",
      timezone: company.timezone || "",
      registration_notes: company.registration_notes || "",
    });
  };

  const saveCompanyEdit = async (companyId) => {
    setEditSaving(true);
    try {
      await fetchJson(`${API}/companies/${encodeURIComponent(companyId)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json", ...authHeaders() },
        body: JSON.stringify(editDraft),
        diagnostic: true,
      });
      setEditingCompanyId("");
      setEditDraft({});
      showToast(`Updated ${companyId}.`, "success");
      await load();
    } catch (e) {
      if (e.status === 401) logout();
      else showToast(getUserFacingError(e, "Failed to update company").message, "error");
    } finally {
      setEditSaving(false);
    }
  };

  const changeCardStatus = async (company, status) => {
    try {
      await fetchJson(`${API}/companies/${encodeURIComponent(company.company_id)}/status`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json", ...authHeaders() },
        body: JSON.stringify({ status, notes: company.registration_notes || null, business_category: company.business_category || null }),
        diagnostic: true,
      });
      showToast(`${company.company_id} is now ${status}.`, status === "approved" ? "success" : "warn");
      await load();
    } catch (e) {
      if (e.status === 401) logout();
      else showToast(getUserFacingError(e, "Failed to update company status").message, "error");
    }
  };

  const toggleCompanyAccess = async (company) => {
    const disabled = company.access_status === "disabled";
    if (!disabled && !window.confirm(`Disable access for ${company.company_id}? Company data will be preserved.`)) return;
    try {
      await fetchJson(`${API}/companies/${encodeURIComponent(company.company_id)}/${disabled ? "enable" : "disable"}`, {
        method: "POST",
        headers: { "Content-Type": "application/json", ...authHeaders() },
        body: disabled ? undefined : JSON.stringify({ reason: "Disabled from Company Manager." }),
        diagnostic: true,
      });
      showToast(`${company.company_id} access ${disabled ? "enabled" : "disabled"}.`, disabled ? "success" : "warn");
      await load();
    } catch (e) {
      if (e.status === 401) logout();
      else showToast(getUserFacingError(e, "Failed to change company access").message, "error");
    }
  };

  const filtered = companies.filter((c) => (filter === "all" ? true : (c.registration_status || "approved") === filter));

  const counts = {
    all: companies.length,
    pending: companies.filter((c) => (c.registration_status || "approved") === "pending").length,
    approved: companies.filter((c) => (c.registration_status || "approved") === "approved").length,
    denied: companies.filter((c) => (c.registration_status || "approved") === "denied").length,
  };

  const toastBg = toast?.type === "success" ? "#166534" : toast?.type === "warn" ? "#92400e" : "#991b1b";

  return (
    <div style={s.page}>
      {/* TOAST */}
      {toast && <div style={{ ...s.toast, background: toastBg }}>{toast.msg}</div>}

      <button style={s.createBtn} onClick={() => { setCreateError(""); setCreateModalOpen(true); }}>
        Create Company
      </button>

      {createModalOpen && (
        <div style={s.overlay} onClick={() => !creatingCompany && setCreateModalOpen(false)}>
          <div style={s.modal} onClick={(event) => event.stopPropagation()}>
        <div style={s.createPanelHeader}>
          <div>
            <h2 style={s.createTitle}>Create Company</h2>
            <p style={s.createSubtitle}>Create a company record here, then approve it below when ready.</p>
          </div>
          <button style={s.closeBtn} onClick={() => !creatingCompany && setCreateModalOpen(false)} aria-label="Close create company modal">
            ✕
          </button>
          <button style={s.seedTemplatesBtn} onClick={seedTemplatesForExistingCompanies}>
            Seed Templates for Existing Companies
          </button>
        </div>
        {createError && <div style={s.errorBox}>{createError}</div>}
        <div style={s.createGrid}>
          <div style={{ ...s.createFieldWrapper, gridColumn: "1 / -1" }}>
            <Field_Floating id="company-manager-business-category" label="Business Category" className="cc-form-floating cc-form-select-floating">
              <select
                className="form-select ui-control-sm cc-form-select"
                style={s.createSelect}
                value={createForm.business_category}
                onChange={(e) => setCreateField("business_category", e.target.value)}
              >
                {BUSINESS_CATEGORIES.map((cat) => (
                  <option key={cat.value} value={cat.value}>
                    {cat.icon} {cat.label}
                  </option>
                ))}
              </select>
            </Field_Floating>
            <span style={s.fieldHint}>
              Tailors default item categories, services, client/task statuses, and templates for this company.
            </span>
          </div>
          <FloatingField id="company-manager-company-id" label="Company ID" style={s.createInput} value={createForm.company_id} onChange={(e) => setCreateField("company_id", e.target.value)} />
          <FloatingField id="company-manager-company-name" label="Company Name" style={s.createInput} value={createForm.company_name} onChange={(e) => setCreateField("company_name", e.target.value)} />
          <FloatingField id="company-manager-company-email" label="Business Email" style={s.createInput} value={createForm.company_email} onChange={(e) => setCreateField("company_email", e.target.value)} />
          <FloatingField id="company-manager-company-phone" label="Phone Number" style={s.createInput} value={createForm.company_phone} onChange={(e) => setCreateField("company_phone", e.target.value)} />
          <FloatingField id="company-manager-company-address" label="Business Address" style={s.createInput} wrapperStyle={{ gridColumn: "1 / -1" }} value={createForm.company_address} onChange={(e) => setCreateField("company_address", e.target.value)} />
          <FloatingField id="company-manager-admin-first-name" label="Admin First Name" style={s.createInput} value={createForm.admin_first_name} onChange={(e) => setCreateField("admin_first_name", e.target.value)} />
          <FloatingField id="company-manager-admin-last-name" label="Admin Last Name" style={s.createInput} value={createForm.admin_last_name} onChange={(e) => setCreateField("admin_last_name", e.target.value)} />
          <FloatingField id="company-manager-admin-username" label="Admin Username" style={s.createInput} value={createForm.admin_username} onChange={(e) => setCreateField("admin_username", e.target.value)} />
          <FloatingField id="company-manager-admin-email" label="Admin Email" style={s.createInput} value={createForm.admin_email} onChange={(e) => setCreateField("admin_email", e.target.value)} />
          <FloatingField id="company-manager-admin-password" label="Admin Password" type="password" style={s.createInput} value={createForm.admin_password} onChange={(e) => setCreateField("admin_password", e.target.value)} />
          <FloatingField id="company-manager-admin-password-confirm" label="Confirm Password" type="password" style={s.createInput} value={createForm.admin_password_confirm} onChange={(e) => setCreateField("admin_password_confirm", e.target.value)} />
        </div>
        <div style={s.createActions}>
          <button style={{ ...s.createBtn, opacity: creatingCompany ? 0.7 : 1 }} onClick={createCompany} disabled={creatingCompany}>
            {creatingCompany ? "Creating..." : "Create Company"}
          </button>
          <button style={s.createResetBtn} onClick={resetCreateForm} disabled={creatingCompany}>
            Reset
          </button>
        </div>
          </div>
        </div>
      )}

      {/* FILTER TABS */}
      <div style={s.tabs}>
        {["all", "pending", "approved", "denied"].map((tab) => (
          <button key={tab} style={{ ...s.tab, ...(filter === tab ? s.tabActive : {}) }} onClick={() => setFilter(tab)}>
            {tab.charAt(0).toUpperCase() + tab.slice(1)}
            <span
              style={{
                ...s.tabBadge,
                background: filter === tab ? "#fff" : "#e2e8f0",
                color: filter === tab ? "#4f46e5" : "#64748b",
              }}
            >
              {counts[tab]}
            </span>
          </button>
        ))}
        <button style={s.refreshBtn} onClick={load} disabled={loading}>
          ↺ Refresh
        </button>
      </div>

      {/* CONTENT */}
      {loading && <div style={s.center}>Loading companies...</div>}
      {error && (
        <div style={s.errorBox}>
          {error}{" "}
          <button style={s.retryBtn} onClick={load}>
            Retry
          </button>
        </div>
      )}

      {!loading && !error && filtered.length === 0 && <div style={s.empty}>No companies match this filter.</div>}

      {!loading && !error && filtered.length > 0 && (
        <div style={s.tableWrap}>
          <table style={s.companyTable}>
            <thead>
              <tr>
                <th style={s.tableHeader}>Company</th>
                <th style={s.tableHeader}>Registration</th>
                <th style={s.tableHeader}>Access</th>
                <th style={s.tableHeader}>Category</th>
                <th style={s.tableHeader}>Users</th>
                <th style={s.tableHeader}>Subscriptions</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((c) => {
                const st = c.registration_status || "approved";
                const sc = STATUS_COLORS[st] || STATUS_COLORS.approved;
                const cat = getCategoryMeta(c.business_category);
                const disabled = c.access_status === "disabled";
                return (
                  <tr key={c.company_id} style={s.tableRow}>
                    <td style={s.tableCell}>
                      <button type="button" style={s.companyNameButton} onClick={() => openReview(c)}>
                        {c.name}
                      </button>
                      <code style={s.cardId}>{c.company_id}</code>
                    </td>
                    <td style={s.tableCell}>
                      <select
                        className="form-select ui-control-sm"
                        style={{ ...s.statusSelect, background: sc.bg, color: sc.color, border: `1px solid ${sc.border}` }}
                        value={st}
                        onChange={(event) => changeCardStatus(c, event.target.value)}
                        aria-label={`Registration status for ${c.company_id}`}
                      >
                        {Object.entries(STATUS_COLORS).map(([value, meta]) => (
                          <option key={value} value={value}>{meta.label}</option>
                        ))}
                      </select>
                    </td>
                    <td style={s.tableCell}>
                      <button type="button" style={disabled ? s.enableButton : s.disableButton} onClick={() => toggleCompanyAccess(c)}>
                        {disabled ? "Enable" : "Active"}
                      </button>
                    </td>
                    <td style={s.tableCell}>{cat.icon} {cat.label}</td>
                    <td style={s.tableCell}>{c.employee_count ?? 0}</td>
                    <td style={s.tableCell}>
                      {c.active_subscription_count ?? 0} active
                      {(c.pending_subscription_count ?? 0) > 0 && <span style={s.pendingText}> · {c.pending_subscription_count} pending</span>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {/* REVIEW MODAL */}
      {selected &&
        (() => {
          const st = selected.registration_status || "approved";
          const sc = STATUS_COLORS[st] || STATUS_COLORS.approved;
          return (
            <div style={s.overlay} onClick={closeReview}>
              <div style={s.modal} onClick={(e) => e.stopPropagation()}>
                <button style={s.closeBtn} onClick={closeReview}>
                  ✕
                </button>

                <h2 style={s.modalTitle}>{selected.name}</h2>
                <code style={s.modalId}>{selected.company_id}</code>

                <div style={s.modalEditGrid}>
                  <FloatingField id={`company-manager-modal-name-${selected.company_id}`} label="Company Name" style={s.createInput} value={editDraft.name || ""} onChange={(event) => setEditDraft((current) => ({ ...current, name: event.target.value }))} />
                  <FloatingField id={`company-manager-modal-email-${selected.company_id}`} label="Business Email" style={s.createInput} value={editDraft.company_email || ""} onChange={(event) => setEditDraft((current) => ({ ...current, company_email: event.target.value }))} />
                  <FloatingField id={`company-manager-modal-phone-${selected.company_id}`} label="Phone Number" style={s.createInput} value={editDraft.company_phone || ""} onChange={(event) => setEditDraft((current) => ({ ...current, company_phone: event.target.value }))} />
                  <FloatingField id={`company-manager-modal-address-${selected.company_id}`} label="Business Address" style={s.createInput} value={editDraft.company_address || ""} onChange={(event) => setEditDraft((current) => ({ ...current, company_address: event.target.value }))} wrapperStyle={{ gridColumn: "1 / -1" }} />
                  <div className="form-floating" style={{ gridColumn: "1 / -1" }}>
                    <select className="form-select ui-control-sm" value={editDraft.business_category || "general"} onChange={(event) => setEditDraft((current) => ({ ...current, business_category: event.target.value }))}>
                      {BUSINESS_CATEGORIES.map((category) => <option key={category.value} value={category.value}>{category.icon} {category.label}</option>)}
                    </select>
                    <label>Business Category</label>
                  </div>
                  <div style={s.modalEditActions}>
                    <button type="button" style={s.createBtn} onClick={() => saveCompanyEdit(selected.company_id)} disabled={editSaving}>
                      {editSaving ? "Saving..." : "Save company details"}
                    </button>
                    <button type="button" style={s.dangerBtn} onClick={() => toggleCompanyAccess(selected)}>
                      {selected.access_status === "disabled" ? "Enable access" : "Disable access"}
                    </button>
                  </div>
                </div>

                <div style={s.modalGrid}>
                  {selected.company_email && (
                    <div style={s.modalRow}>
                      <span style={s.modalLabel}>Email</span>
                      {selected.company_email}
                    </div>
                  )}
                  {selected.company_phone && (
                    <div style={s.modalRow}>
                      <span style={s.modalLabel}>Phone</span>
                      {selected.company_phone}
                    </div>
                  )}
                  {selected.company_address && (
                    <div style={s.modalRow}>
                      <span style={s.modalLabel}>Address</span>
                      {selected.company_address}
                    </div>
                  )}
                  <div style={s.modalRow}>
                    <span style={s.modalLabel}>Category</span>
                    <span style={{ fontWeight: 600, color: "#4f46e5" }}>
                      {getCategoryMeta(selected.business_category).icon} {getCategoryMeta(selected.business_category).label}
                    </span>
                  </div>
                  <div style={s.modalRow}>
                    <span style={s.modalLabel}>Users</span>
                    {selected.employee_count ?? 0}
                  </div>
                  <div style={s.modalRow}>
                    <span style={s.modalLabel}>Status</span>
                    <span style={{ ...s.badge, background: sc.bg, color: sc.color, border: `1px solid ${sc.border}` }}>{sc.label}</span>
                  </div>
                </div>

                <div style={s.userPanel}>
                  <div style={s.userPanelTitle}>Subscription access</div>
                  <div className="form-floating mb-2">
                    <select className="form-select ui-control-sm" value={subscriptionPlan} onChange={(event) => setSubscriptionPlan(event.target.value)} disabled={subscriptionSaving}>
                      <option value="none">No plan assigned</option>
                      <option value="starter">Starter</option>
                      <option value="professional">Professional</option>
                      <option value="enterprise">Enterprise</option>
                    </select>
                    <label>Subscription plan</label>
                  </div>
                  <div className="d-flex flex-column gap-1">
                    {SUBSCRIPTION_FEATURES.map((feature) => (
                      <label key={feature.value} className="align-items-center d-flex gap-2 small">
                        <InputCheckbox
                          checked={subscriptionFeatures.includes(feature.value)}
                          onChange={(event) => setSubscriptionFeatures((current) => event.target.checked
                            ? [...new Set([...current, feature.value])]
                            : current.filter((value) => value !== feature.value))}
                          disabled={subscriptionSaving}
                        />
                        {feature.label}
                      </label>
                    ))}
                  </div>
                  <button type="button" className="btn btn-primary btn-sm mt-2" onClick={saveSubscription} disabled={subscriptionSaving}>
                    {subscriptionSaving ? "Saving..." : "Save subscription access"}
                  </button>
                </div>

                <div style={s.userPanel}>
                  <div style={s.userPanelTitle}>Company Users</div>
                  {usersLoading && <div style={s.userPanelHint}>Loading users...</div>}
                  {!usersLoading && companyUsers.length === 0 && <div style={s.userPanelHint}>No users found for this company.</div>}
                  {!usersLoading && companyUsers.length > 0 && (
                    <div style={s.userList}>
                      {companyUsers.map((user) => (
                        <div key={user.id} style={s.userRow}>
                          <div>
                            <div style={s.userName}>
                              {user.first_name} {user.last_name}
                            </div>
                            <div style={s.userMeta}>
                              @{user.username} · {user.role}
                            </div>
                          </div>
                          <button style={s.userEditBtn} onClick={() => openCredentialEditor(user)} disabled={credentialSaving}>
                            Edit Login
                          </button>
                        </div>
                      ))}
                    </div>
                  )}

                  {editingUser && (
                    <div style={s.credentialBox}>
                      <div style={s.credentialTitle}>
                        Update Login for {editingUser.first_name} {editingUser.last_name}
                      </div>
                      <div style={s.credentialField}>
                        <label style={s.notesLabel}>Username</label>
                        <input style={s.credentialInput} value={credentialForm.username} onChange={(e) => setCredentialForm((prev) => ({ ...prev, username: e.target.value }))} disabled={credentialSaving} />
                      </div>
                      <div style={s.credentialField}>
                        <label style={s.notesLabel}>New Password (optional)</label>
                        <input type="password" style={s.credentialInput} value={credentialForm.password} onChange={(e) => setCredentialForm((prev) => ({ ...prev, password: e.target.value }))} placeholder="Leave blank to keep current password" disabled={credentialSaving} />
                      </div>
                      <label style={s.checkboxRow}>
                        <input type="checkbox" checked={credentialForm.force_password_reset} onChange={(e) => setCredentialForm((prev) => ({ ...prev, force_password_reset: e.target.checked }))} disabled={credentialSaving} />
                        Force password reset on next login
                      </label>
                      <div style={s.credentialActions}>
                        <button style={{ ...s.approveBtn, opacity: credentialSaving ? 0.6 : 1 }} onClick={saveCredentials} disabled={credentialSaving}>
                          {credentialSaving ? "Saving..." : "Save Login"}
                        </button>
                        <button style={s.credentialCancelBtn} onClick={cancelCredentialEditor} disabled={credentialSaving}>
                          Cancel
                        </button>
                      </div>
                    </div>
                  )}
                </div>

                <div style={{ marginBottom: "1.25rem" }}>
                  <label style={s.notesLabel}>Business Category</label>
                  <select
                    style={s.createSelect}
                    value={modalCategory}
                    onChange={(e) => setModalCategory(e.target.value)}
                    disabled={saving}
                  >
                    {BUSINESS_CATEGORIES.map((cat) => (
                      <option key={cat.value} value={cat.value}>
                        {cat.icon} {cat.label}
                      </option>
                    ))}
                  </select>
                  <span style={s.fieldHint}>
                    Approving will seed tailored presets for this business category.
                  </span>
                </div>

                <div style={{ marginBottom: "1.25rem" }}>
                  <label style={s.notesLabel}>Internal Notes (optional)</label>
                  <textarea style={s.notesInput} rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Add a note about this decision..." disabled={saving} />
                </div>

                <div style={s.modalActions}>
                  <button style={{ ...s.approveBtn, opacity: saving ? 0.6 : 1 }} onClick={() => updateStatus("approved")} disabled={saving}>
                    {saving ? "Saving..." : "✓ Approve"}
                  </button>
                  <button style={{ ...s.denyBtn, opacity: saving ? 0.6 : 1 }} onClick={() => updateStatus("denied")} disabled={saving}>
                    {saving ? "Saving..." : "✕ Deny"}
                  </button>
                </div>
              </div>
            </div>
          );
        })()}
    </div>
  );
}

const s = {
  page: { padding: "2rem", maxWidth: 1100, margin: "0 auto" },
  createPanel: {
    background: "#fff",
    border: "1px solid #e2e8f0",
    borderRadius: "0.75rem",
    padding: "1rem",
    boxShadow: "0 1px 4px rgba(0,0,0,0.05)",
    marginBottom: "1rem",
  },
  createPanelHeader: { display: "flex", justifyContent: "space-between", gap: "1rem", alignItems: "center", marginBottom: "1rem", flexWrap: "wrap" },
  createTitle: { fontSize: "1.15rem", fontWeight: 700, color: "#0f172a", marginBottom: "0.15rem" },
  createSubtitle: { color: "#64748b", fontSize: "0.85rem", margin: 0 },
  seedTemplatesBtn: { padding: "0.6rem 0.9rem", borderRadius: "0.375rem", border: "1px solid #cbd5e1", background: "#f8fafc", color: "#334155", fontWeight: 700, cursor: "pointer" },
  createGrid: { display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: "0.65rem" },
  createFieldWrapper: { display: "flex", flexDirection: "column", gap: "0.25rem" },
  fieldLabel: { fontSize: "0.8rem", fontWeight: 600, color: "#475569" },
  fieldHint: { fontSize: "0.75rem", color: "#64748b", fontStyle: "italic", marginTop: "0.15rem" },
  createSelect: { padding: "0.7rem 0.8rem", border: "1px solid #cbd5e1", borderRadius: "0.375rem", fontSize: "0.9rem", outline: "none", background: "#fff", cursor: "pointer", width: "100%", boxSizing: "border-box" },
  createInput: { padding: "0.7rem 0.8rem", border: "1px solid #cbd5e1", borderRadius: "0.375rem", fontSize: "0.9rem", outline: "none" },
  createActions: { display: "flex", gap: "0.75rem", marginTop: "0.9rem", flexWrap: "wrap" },
  createBtn: { padding: "0.7rem 1rem", background: "#4f46e5", color: "#fff", border: "none", borderRadius: "0.375rem", fontWeight: 700, cursor: "pointer" },
  createResetBtn: { padding: "0.7rem 1rem", background: "#fff", color: "#475569", border: "1px solid #cbd5e1", borderRadius: "0.375rem", fontWeight: 700, cursor: "pointer" },
  tabs: { display: "flex", gap: "0.5rem", marginBottom: "1.5rem", flexWrap: "wrap", alignItems: "center" },
  tab: {
    padding: "0.5rem 1rem",
    border: "1px solid #e2e8f0",
    borderRadius: "0.375rem",
    background: "#fff",
    cursor: "pointer",
    fontWeight: 600,
    fontSize: "0.875rem",
    color: "#64748b",
    display: "flex",
    alignItems: "center",
    gap: "0.4rem",
  },
  tabActive: { background: "#4f46e5", color: "#fff", borderColor: "#4f46e5" },
  tabBadge: { borderRadius: "9999px", padding: "0.1rem 0.5rem", fontSize: "0.75rem", fontWeight: 700 },
  refreshBtn: {
    marginLeft: "auto",
    padding: "0.5rem 1rem",
    background: "#f8fafc",
    border: "1px solid #e2e8f0",
    borderRadius: "0.375rem",
    cursor: "pointer",
    fontSize: "0.85rem",
    color: "#475569",
    fontWeight: 600,
  },
  grid: { display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(300px, 1fr))", gap: "1rem" },
  card: {
    background: "#fff",
    border: "1px solid #e2e8f0",
    borderRadius: "0.75rem",
    padding: "1.25rem",
    boxShadow: "0 1px 4px rgba(0,0,0,0.05)",
    display: "flex",
    flexDirection: "column",
    gap: "0",
  },
  cardTop: { display: "flex", justifyContent: "space-between", alignItems: "flex-start", marginBottom: "0.75rem" },
  statusSelect: { width: "auto", minWidth: "6.5rem", padding: "0.35rem 1.8rem 0.35rem 0.55rem", borderRadius: "9999px", fontSize: "0.75rem", fontWeight: 700 },
  editGrid: { display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: "0.65rem", marginBottom: "0.75rem" },
  cardCategory: { display: "inline-flex", alignItems: "center", gap: "0.35rem", fontSize: "0.8rem", color: "#4f46e5", fontWeight: 600, background: "#eef2ff", padding: "0.2rem 0.6rem", borderRadius: "0.25rem", marginBottom: "0.6rem", width: "fit-content" },
  cardName: { fontWeight: 700, color: "#0f172a", fontSize: "1rem" },
  cardId: { fontSize: "0.8rem", color: "#94a3b8", marginTop: "0.15rem", display: "block" },
  cardMeta: { display: "flex", flexDirection: "column", gap: "0.25rem", fontSize: "0.8rem", color: "#64748b", marginBottom: "0.75rem" },
  cardNotes: { fontSize: "0.8rem", color: "#94a3b8", fontStyle: "italic", marginBottom: "0.75rem" },
  badge: { borderRadius: "9999px", padding: "0.25rem 0.75rem", fontSize: "0.75rem", fontWeight: 700, whiteSpace: "nowrap" },
  reviewBtn: {
    marginTop: "auto",
    padding: "0.5rem",
    background: "#f8fafc",
    border: "1px solid #e2e8f0",
    borderRadius: "0.375rem",
    cursor: "pointer",
    fontWeight: 600,
    fontSize: "0.85rem",
    color: "#4f46e5",
    width: "100%",
  },
  cardActions: { display: "flex", flexWrap: "wrap", gap: "0.45rem", marginTop: "auto" },
  dangerBtn: { padding: "0.5rem 0.7rem", background: "#fff1f2", color: "#be123c", border: "1px solid #fecdd3", borderRadius: "0.375rem", fontWeight: 700, cursor: "pointer" },
  tableWrap: { overflowX: "auto", background: "#fff", border: "1px solid #e2e8f0", borderRadius: "0.75rem" },
  companyTable: { width: "100%", borderCollapse: "collapse", minWidth: 720 },
  tableHeader: { padding: "0.75rem", background: "#f8fafc", borderBottom: "1px solid #e2e8f0", color: "#475569", textAlign: "left", fontSize: "0.78rem", fontWeight: 700 },
  tableRow: { borderBottom: "1px solid #e2e8f0" },
  tableCell: { padding: "0.75rem", color: "#334155", fontSize: "0.82rem", verticalAlign: "middle" },
  companyNameButton: { display: "block", padding: 0, border: 0, background: "transparent", color: "#4f46e5", fontSize: "0.9rem", fontWeight: 700, cursor: "pointer", textAlign: "left" },
  pendingText: { color: "#b45309", fontWeight: 600 },
  disableButton: { padding: "0.35rem 0.6rem", border: "1px solid #bbf7d0", borderRadius: "9999px", background: "#f0fdf4", color: "#166534", fontWeight: 700, cursor: "pointer" },
  enableButton: { padding: "0.35rem 0.6rem", border: "1px solid #bfdbfe", borderRadius: "9999px", background: "#eff6ff", color: "#1d4ed8", fontWeight: 700, cursor: "pointer" },
  center: { textAlign: "center", padding: "3rem", color: "#64748b" },
  empty: { textAlign: "center", padding: "3rem", color: "#94a3b8" },
  errorBox: { background: "#fee2e2", color: "#dc2626", padding: "1rem", borderRadius: "0.375rem", marginBottom: "1rem", display: "flex", gap: "1rem", alignItems: "center" },
  retryBtn: { background: "none", border: "1px solid #dc2626", color: "#dc2626", borderRadius: "0.25rem", padding: "0.25rem 0.75rem", cursor: "pointer", fontWeight: 600 },
  toast: {
    position: "fixed",
    top: "1.5rem",
    right: "1.5rem",
    color: "#fff",
    padding: "0.75rem 1.25rem",
    borderRadius: "0.5rem",
    fontWeight: 600,
    fontSize: "0.9rem",
    zIndex: 9999,
    boxShadow: "0 4px 12px rgba(0,0,0,0.2)",
  },
  overlay: {
    position: "fixed",
    inset: 0,
    background: "rgba(0,0,0,0.5)",
    display: "flex",
    alignItems: "center",
    justifyContent: "center",
    zIndex: 1000,
    padding: "1rem",
  },
  modal: {
    background: "#fff",
    borderRadius: "0.75rem",
    padding: "2rem",
    width: "100%",
    maxWidth: 520,
    maxHeight: "calc(100vh - 2rem)",
    overflowY: "auto",
    position: "relative",
    boxShadow: "0 20px 60px rgba(0,0,0,0.25)",
  },
  closeBtn: { position: "absolute", top: "1rem", right: "1rem", background: "none", border: "none", fontSize: "1.1rem", cursor: "pointer", color: "#94a3b8" },
  modalTitle: { fontSize: "1.3rem", fontWeight: 700, color: "#0f172a", marginBottom: "0.2rem" },
  modalId: { fontSize: "0.85rem", color: "#64748b", display: "block", marginBottom: "1.25rem" },
  modalEditGrid: { display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: "0.65rem", marginBottom: "1.25rem" },
  modalEditActions: { gridColumn: "1 / -1", display: "flex", flexWrap: "wrap", gap: "0.5rem", justifyContent: "flex-end" },
  modalGrid: { marginBottom: "1.25rem" },
  modalRow: { display: "flex", gap: "0.75rem", fontSize: "0.875rem", color: "#1e293b", marginBottom: "0.5rem", alignItems: "center" },
  modalLabel: { color: "#94a3b8", fontWeight: 600, minWidth: 80, fontSize: "0.8rem" },
  notesLabel: { fontWeight: 600, fontSize: "0.85rem", color: "#1e293b", display: "block", marginBottom: "0.4rem" },
  notesInput: {
    width: "100%",
    padding: "0.6rem 0.75rem",
    border: "1px solid #cbd5e1",
    borderRadius: "0.375rem",
    fontSize: "0.875rem",
    fontFamily: "inherit",
    resize: "vertical",
    boxSizing: "border-box",
  },
  userPanel: {
    marginBottom: "1.25rem",
    border: "1px solid #e2e8f0",
    borderRadius: "0.5rem",
    padding: "0.9rem",
    background: "#f8fafc",
  },
  userPanelTitle: {
    fontWeight: 700,
    color: "#0f172a",
    fontSize: "0.9rem",
    marginBottom: "0.6rem",
  },
  userPanelHint: {
    fontSize: "0.85rem",
    color: "#64748b",
  },
  userList: {
    display: "flex",
    flexDirection: "column",
    gap: "0.5rem",
  },
  userRow: {
    display: "flex",
    justifyContent: "space-between",
    alignItems: "center",
    gap: "0.75rem",
    padding: "0.55rem 0.65rem",
    borderRadius: "0.4rem",
    background: "#fff",
    border: "1px solid #e2e8f0",
  },
  userName: {
    fontWeight: 600,
    color: "#1e293b",
    fontSize: "0.85rem",
  },
  userMeta: {
    fontSize: "0.78rem",
    color: "#64748b",
  },
  userEditBtn: {
    border: "1px solid #cbd5e1",
    background: "#fff",
    color: "#4f46e5",
    fontWeight: 600,
    borderRadius: "0.35rem",
    padding: "0.35rem 0.65rem",
    cursor: "pointer",
    fontSize: "0.78rem",
    whiteSpace: "nowrap",
  },
  credentialBox: {
    marginTop: "0.75rem",
    background: "#fff",
    border: "1px solid #dbeafe",
    borderRadius: "0.45rem",
    padding: "0.75rem",
  },
  credentialTitle: {
    fontWeight: 700,
    color: "#1e3a8a",
    fontSize: "0.83rem",
    marginBottom: "0.55rem",
  },
  credentialField: {
    marginBottom: "0.55rem",
  },
  credentialInput: {
    width: "100%",
    padding: "0.55rem 0.65rem",
    border: "1px solid #cbd5e1",
    borderRadius: "0.35rem",
    fontSize: "0.84rem",
    boxSizing: "border-box",
    fontFamily: "inherit",
  },
  checkboxRow: {
    display: "flex",
    alignItems: "center",
    gap: "0.45rem",
    color: "#334155",
    fontSize: "0.82rem",
    marginBottom: "0.7rem",
  },
  credentialActions: {
    display: "flex",
    gap: "0.6rem",
  },
  credentialCancelBtn: {
    flex: 1,
    padding: "0.75rem",
    background: "#e2e8f0",
    color: "#334155",
    border: "none",
    borderRadius: "0.375rem",
    fontWeight: 700,
    cursor: "pointer",
    fontSize: "0.95rem",
  },
  modalActions: { display: "flex", gap: "0.75rem" },
  approveBtn: { flex: 1, padding: "0.75rem", background: "#16a34a", color: "#fff", border: "none", borderRadius: "0.375rem", fontWeight: 700, cursor: "pointer", fontSize: "0.95rem" },
  denyBtn: { flex: 1, padding: "0.75rem", background: "#dc2626", color: "#fff", border: "none", borderRadius: "0.375rem", fontWeight: 700, cursor: "pointer", fontSize: "0.95rem" },
};
