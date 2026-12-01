/**
 * CLIENT PORTAL API SERVICE
 * Axios client that talks to the client-api service.
 * Same patterns as the internal app's api.js.
 */
import axios from "axios";

const flattenErrorDetail = (detail) => {
  if (!detail) return [];

  if (typeof detail === "string") return [detail];

  if (Array.isArray(detail)) {
    return detail.flatMap((item) => flattenErrorDetail(item));
  }

  if (typeof detail === "object") {
    if (typeof detail.msg === "string") {
      return [detail.msg];
    }

    const values = Object.values(detail);
    if (values.length) {
      return values.flatMap((value) => flattenErrorDetail(value));
    }

    return [JSON.stringify(detail)];
  }

  return [String(detail)];
};

const isSafeMessage = (value) => {
  if (typeof value !== "string") return false;
  const message = value.trim();
  if (!message || message.length > 240) return false;
  return !/(traceback|stack trace|sql syntax|parameter|password_hash|\/api\/|https?:\/\/|->| at [A-Za-z]:\\)/i.test(message);
};

const getRequestId = (error) => {
  const headers = error?.response?.headers;
  return headers?.["x-request-id"] || headers?.["X-Request-ID"] || error?.response?.data?.request_id || null;
};

export function getUserFacingApiError(error, fallback = "Request failed", options = {}) {
  const status = error?.response?.status;
  const detail = error?.response?.data?.detail;
  const message = error?.response?.data?.message;
  const serverMessage = [...flattenErrorDetail(detail), ...flattenErrorDetail(message)]
    .map((part) => String(part).trim())
    .find(isSafeMessage);
  let userMessage = fallback;

  if (!error) {
    userMessage = fallback;
  } else if (!error.response) {
    userMessage = "We could not connect to the server. Check your connection and try again.";
  } else if (status === 401) {
    userMessage = "Your sign-in could not be verified. Check your credentials and try again.";
  } else if (status === 403) {
    userMessage = "You do not have permission to complete this action.";
  } else if (status === 404) {
    userMessage = "The requested item could not be found.";
  } else if (status === 409) {
    userMessage = serverMessage || "This request conflicts with information that already exists.";
  } else if (status === 400 || status === 422) {
    userMessage = serverMessage || "Some of the information could not be processed. Review the form and try again.";
  } else if (status >= 500) {
    userMessage = "We could not complete this operation. Please try again.";
  } else if (serverMessage) {
    userMessage = serverMessage;
  } else if (options.allowErrorMessage !== false && isSafeMessage(error?.message)) {
    userMessage = error.message.trim();
  }

  return {
    message: userMessage,
    requestId: getRequestId(error),
    solutionUrl: error?.response?.data?.solution_url || import.meta.env.VITE_SUPPORT_URL || null,
  };
}

export const getUserFacingApiErrorMessage = (error, fallback = "Request failed") => getUserFacingApiError(error, fallback).message;
export const getDetailedApiErrorMessage = getUserFacingApiErrorMessage;

function normalizeAxiosError(error, fallback = "Request failed") {
  if (!error) return error;

  const userFacing = getUserFacingApiError(error, fallback);

  error.message = userFacing.message;
  error.userFacing = userFacing;

  if (error.response) {
    if (!error.response.data || typeof error.response.data !== "object") {
      error.response.data = { detail: userFacing.message };
    } else {
      error.response.data.detail = userFacing.message;
      error.response.data.message = userFacing.message;
      if (userFacing.requestId) error.response.data.request_id = userFacing.requestId;
    }
  }

  return error;
}

function normalizeClientApiBase(rawBase) {
  const fallback = "https://api.vadpivi.com/api/client";
  const trimmed = String(rawBase || "").trim();

  if (!trimmed) return fallback;

  // Guard: if the URL points at the portal itself (same origin), fall back to
  // the hardcoded client-api URL so we don't recurse into ourselves.
  try {
    const parsed = new URL(trimmed.endsWith("/api/client") ? trimmed : `${trimmed}/api/client`);
    if (typeof window !== "undefined" && parsed.origin === window.location.origin) {
      console.warn("[api] VITE_CLIENT_API_URL appears to point at the portal itself. Using fallback:", fallback);
      return fallback;
    }
  } catch {
    /* ignore parse errors */
  }

  if (trimmed.endsWith("/api/client")) return trimmed;
  if (trimmed.endsWith("/api/client/")) return trimmed.slice(0, -1);
  return `${trimmed.replace(/\/+$/, "")}/api/client`;
}

const isDev = import.meta.env.DEV;
const CLIENT_API_BASE = normalizeClientApiBase(import.meta.env.VITE_CLIENT_API_URL);
const BASE = isDev
  ? "/api/client" // Proxied by Vite dev server
  : CLIENT_API_BASE;

const api = axios.create({
  baseURL: BASE,
  timeout: 30_000,
});

// Attach auth token on every request
api.interceptors.request.use((config) => {
  const token = localStorage.getItem("cp_token");
  if (token) config.headers["Authorization"] = `Bearer ${token}`;
  return config;
});

// Handle 401 — token expired → redirect to login
api.interceptors.response.use(
  (res) => res,
  (err) => {
    if (err.response?.status === 401) {
      localStorage.removeItem("cp_token");
      localStorage.removeItem("cp_client");
      window.location.href = "/login";
    }
    return Promise.reject(normalizeAxiosError(err));
  }
);

// ── Companies (public) ───────────────────────────────────────────────────────
export const companiesAPI = {
  getBranding: async (companyId) => {
    const res = await fetch(`${BASE}/companies/${encodeURIComponent(companyId)}/branding`, {
      cache: "default",
      headers: { Accept: "application/json" },
    });
    if (!res.ok) return null;
    try {
      return await res.json();
    } catch {
      return null;
    }
  },
  heroImageUrl: (companyId) => `${BASE}/companies/${encodeURIComponent(companyId)}/hero-image`,
  getAll: async () => {
    const response = await fetch(`${BASE}/companies?t=${Date.now()}`, {
      cache: "no-store",
      headers: {
        Accept: "application/json",
      },
    });

    if (!response.ok) {
      throw new Error(`Could not load businesses (${response.status} from ${BASE}/companies).`);
    }

    const contentType = response.headers.get("content-type") || "";
    if (!contentType.includes("application/json")) {
      throw new Error(`Expected JSON from ${BASE}/companies but got "${contentType || "no content-type"}". ` + `Check that the client-api server is running and VITE_CLIENT_API_URL is set correctly.`);
    }

    const data = await response.json();
    if (Array.isArray(data)) return data;
    if (Array.isArray(data?.data)) return data.data;
    if (Array.isArray(data?.results)) return data.results;
    if (Array.isArray(data?.items)) return data.items;
    if (Array.isArray(data?.companies)) return data.companies;
    if (data && typeof data === "object") {
      const firstArray = Object.values(data).find((value) => Array.isArray(value));
      if (Array.isArray(firstArray)) return firstArray;
    }
    return [];
  },
  logoUrl: (companyId) => `${BASE}/companies/${companyId}/logo`,
};

// ── Auth ─────────────────────────────────────────────────────────────────────
export const authAPI = {
  register: (data) => api.post("/auth/register", data).then((r) => r.data),
  requestAccountClaim: (data) => api.post("/auth/claim-account", data).then((r) => r.data),
  confirmAccountClaim: (data) => api.post("/auth/claim-account/verify", data).then((r) => r.data),
  login: (data) => api.post("/auth/login", data).then((r) => r.data),
  requestPasswordReset: (data) => api.post("/auth/request-password-reset", data).then((r) => r.data),
  resetPassword: (data) => api.post("/auth/reset-password", data).then((r) => r.data),
  me: () => api.get("/auth/me").then((r) => r.data),
  updateMe: (data) => api.patch("/auth/me", data).then((r) => r.data),
};

export const subscriptionsAPI = {
  getAvailable: () => api.get("/subscriptions/available").then((r) => r.data),
  getAll: () => api.get("/subscriptions").then((r) => r.data),
  request: (data) => api.post("/subscriptions", data).then((r) => r.data),
};

// ── Catalog ───────────────────────────────────────────────────────────────────
function toArray(data) {
  if (Array.isArray(data)) return data;
  if (Array.isArray(data?.items)) return data.items;
  if (Array.isArray(data?.data)) return data.data;
  if (Array.isArray(data?.results)) return data.results;
  return [];
}

export const catalogAPI = {
  getProducts: (params) => api.get("/catalog/products", { params }).then((r) => toArray(r.data)),
  getProduct: (id, companyId) => api.get(`/catalog/products/${id}`, { params: { company_id: companyId } }).then((r) => r.data),
  getServices: (params) => api.get("/catalog/services", { params }).then((r) => toArray(r.data)),
  getService: (id, companyId) => api.get(`/catalog/services/${id}`, { params: { company_id: companyId } }).then((r) => r.data),
  getAvailability: (serviceId, companyId, params = {}) => api.get(`/catalog/services/${serviceId}/availability`, { params: { company_id: companyId, ...params } }).then((r) => r.data),
};

// ── Cart (DB-backed) ──────────────────────────────────────────────────────────
export const cartAPI = {
  getAll: () => api.get("/cart").then((r) => r.data),
  upsert: (item) => api.put("/cart/item", item).then((r) => r.data),
  remove: (key) => api.delete(`/cart/item/${encodeURIComponent(key)}`).then((r) => r.data),
  clear: () => api.delete("/cart").then((r) => r.data),
};

// ── Bookings ──────────────────────────────────────────────────────────────────
export const bookingsAPI = {
  create: (data) => api.post("/bookings", data).then((r) => r.data),
  getAll: () => api.get("/bookings").then((r) => r.data),
  getOne: (id) => api.get(`/bookings/${id}`).then((r) => r.data),
  cancel: (id) => api.patch(`/bookings/${id}/cancel`).then((r) => r.data),
  reschedule: (id, appointment_date) => api.patch(`/bookings/${id}/reschedule`, { appointment_date }).then((r) => r.data),
};

// ── Orders ────────────────────────────────────────────────────────────────────
export const ordersAPI = {
  checkout: (data) => api.post("/orders/checkout", data).then((r) => r.data),
  pay: (id, data = {}) => api.post(`/orders/${id}/pay`, data).then((r) => r.data),
  getAll: () => api.get("/orders").then((r) => r.data),
  getOne: (id) => api.get(`/orders/${id}`).then((r) => r.data),
  getItems: (id) => api.get(`/orders/${id}/items`).then((r) => r.data),
};

export default api;
