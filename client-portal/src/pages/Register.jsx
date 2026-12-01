import React, { useState } from "react";
import { Link, useNavigate, useLocation } from "react-router-dom";
import { ArrowLeftIcon } from "@heroicons/react/24/outline";
import { authAPI, companiesAPI } from "../services/api";
import useStore from "../store/useStore";

export default function Register() {
  const navigate = useNavigate();
  const location = useLocation();
  const setAuth = useStore((s) => s.setAuth);
  const loadCart = useStore((s) => s.loadCart);
  const preselected = location.state?.company || null;
  const hasLogo = Boolean(preselected?.has_logo_data);
  const logoSrc = hasLogo ? companiesAPI.logoUrl(preselected.company_id) : null;

  const [form, setForm] = useState({ name: "", email: "", password: "", confirm: "", phone: "", company_id: preselected?.company_id || "" });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [claimMode, setClaimMode] = useState(false);
  const [claimCode, setClaimCode] = useState("");
  const [claimNotice, setClaimNotice] = useState("");

  function finishRegistration(data) {
    setAuth({ id: data.client_id, name: data.name, email: data.email, membership_tier: data.membership_tier }, data.access_token, form.company_id);
    return loadCart().then(() => navigate("/shop"));
  }

  async function handleSubmit(e) {
    e.preventDefault();
    setError(null);
    setClaimNotice("");
    if (form.password !== form.confirm) {
      setError("Passwords do not match.");
      return;
    }
    setLoading(true);
    try {
      if (claimMode) {
        const data = await authAPI.confirmAccountClaim({
          email: form.email,
          company_id: form.company_id,
          code: claimCode.trim(),
          new_password: form.password,
        });
        await finishRegistration(data);
        return;
      }

      const { confirm, ...payload } = form;
      try {
        const data = await authAPI.register(payload);
        await finishRegistration(data);
      } catch (registerError) {
        if (
          registerError.response?.status !== 409
          || registerError.response?.data?.detail !== "An account with this email already exists."
        ) {
          throw registerError;
        }
        const claim = await authAPI.requestAccountClaim({
          email: form.email,
          company_id: form.company_id,
        });
        setClaimMode(true);
        setClaimNotice(claim.message || "Enter the email verification code to claim your account.");
      }
    } catch (err) {
      setError(err.response?.data?.detail || "Registration failed.");
    } finally {
      setLoading(false);
    }
  }

  async function handleResendCode() {
    setError(null);
    setClaimNotice("");
    setLoading(true);
    try {
      const claim = await authAPI.requestAccountClaim({
        email: form.email,
        company_id: form.company_id,
      });
      setClaimNotice(claim.message || "A new verification code was sent.");
    } catch (err) {
      setError(err.response?.data?.detail || "Could not resend the verification code.");
    } finally {
      setLoading(false);
    }
  }

  const f = (field) => ({ value: form[field], onChange: (e) => setForm((p) => ({ ...p, [field]: e.target.value })) });

  return (
    <div className="min-h-screen flex items-center justify-center bg-gray-50 px-1">
      <div className="w-full max-w-sm">
        <button onClick={() => navigate("/")} className="flex items-center gap-1.5 text-sm text-gray-400 hover:text-gray-700 transition-colors mb-6">
          <ArrowLeftIcon className="w-4 h-4" />
          All businesses
        </button>
        <div className="text-center mb-8">
          {preselected && logoSrc && (
            <div className="w-20 h-20 rounded-2xl overflow-hidden mx-auto mb-4 shadow-lg">
              <img src={logoSrc} alt={preselected.name} className="w-full h-full object-contain" />
            </div>
          )}
          <h1 className="text-2xl font-bold text-gray-900">{claimMode ? "Claim Your Account" : "Create Account"}</h1>
          <p className="text-sm text-gray-500 mt-1">{preselected ? `Join ${preselected.name}` : "Join the client portal"}</p>
        </div>

        <div className="card">
          <form onSubmit={handleSubmit} className="space-y-4">
            {!claimMode && <div>
              <label className="form-label">Full Name</label>
              <input className="form-input" placeholder="Jane Smith" required {...f("name")} />
            </div>}
            <div>
              <label className="form-label">Email</label>
              <input className="form-input" type="email" placeholder="jane@example.com" required disabled={claimMode} {...f("email")} />
            </div>
            {!claimMode && <div>
              <label className="form-label">Phone (optional)</label>
              <input className="form-input" placeholder="555-1234" {...f("phone")} />
            </div>}
            {!preselected && (
              <div>
                <label className="form-label">Company ID</label>
                <input className="form-input" placeholder="acme-corp" required disabled={claimMode} {...f("company_id")} />
              </div>
            )}
            {claimMode && <div>
              <label className="form-label">Email verification code</label>
              <input
                className="form-input"
                inputMode="numeric"
                autoComplete="one-time-code"
                maxLength={8}
                placeholder="8-digit code"
                required
                value={claimCode}
                onChange={(e) => setClaimCode(e.target.value.replace(/\D/g, "").slice(0, 8))}
              />
            </div>}
            <div>
              <label className="form-label">{claimMode ? "Choose a password" : "Password"}</label>
              <input className="form-input" type="password" placeholder="••••••••" required {...f("password")} />
            </div>
            <div>
              <label className="form-label">Confirm Password</label>
              <input className="form-input" type="password" placeholder="••••••••" required {...f("confirm")} />
            </div>

            {error && <p className="text-sm text-red-600 bg-red-50 rounded-lg px-1 py-0">{error}</p>}
            {claimNotice && <p className="text-sm text-green-700 bg-green-50 rounded-lg px-3 py-2" role="status">{claimNotice}</p>}

            <button type="submit" disabled={loading} className="btn-primary w-full justify-center py-2.5 disabled:opacity-50">
              {loading ? (claimMode ? "Verifying…" : "Creating account…") : (claimMode ? "Verify and create account" : "Create Account")}
            </button>
            {claimMode && <button type="button" onClick={handleResendCode} disabled={loading} className="w-full text-sm text-primary hover:underline disabled:opacity-50">
              Resend verification code
            </button>}
          </form>

          <p className="text-center text-sm text-gray-500 mt-4">
            Already have an account?{" "}
            <Link to="/login" className="text-primary font-medium hover:underline">
              Sign in
            </Link>
          </p>
        </div>
      </div>
    </div>
  );
}
