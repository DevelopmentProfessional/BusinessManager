const isSafeMessage = (value) => {
  if (typeof value !== "string") return false;
  const message = value.trim();
  if (!message || message.length > 240) return false;
  return !/(traceback|stack trace|sql syntax|parameter|password_hash|\/api\/|https?:\/\/|->| at [A-Za-z]:\\)/i.test(message);
};

export function getUserFacingError(error, fallback = "We could not complete this operation.") {
  const status = error?.response?.status || error?.status;
  const data = error?.response?.data || error?.data || {};
  const candidates = [data.detail, data.message].flatMap((value) => (Array.isArray(value) ? value : [value]));
  const serverMessage = candidates.map((value) => (typeof value === "object" ? value?.msg : value)).find(isSafeMessage);
  let message = fallback;

  if (!error) {
    message = fallback;
  } else if (!status) {
    message = "We could not connect to the server. Check your connection and try again.";
  } else if (status === 401) {
    message = "Your sign-in could not be verified. Check your credentials and try again.";
  } else if (status === 403) {
    message = "You do not have permission to complete this action.";
  } else if (status === 404) {
    message = "The requested company or item could not be found.";
  } else if (status === 409) {
    message = serverMessage || "This request conflicts with information that already exists.";
  } else if (status === 400 || status === 422) {
    message = serverMessage || "Some of the information could not be processed. Review the form and try again.";
  } else if (status >= 500) {
    message = "We could not complete this operation. Please try again.";
  } else if (serverMessage) {
    message = serverMessage;
  } else if (isSafeMessage(error?.message)) {
    message = error.message.trim();
  }

  return {
    message,
    requestId: error?.response?.headers?.get?.("x-request-id") || error?.requestId || data.request_id || null,
    solutionUrl: data.solution_url || import.meta.env.VITE_SUPPORT_URL || null,
  };
}

export async function fetchJson(url, options = {}) {
  const response = await fetch(url, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error("Request failed");
    error.status = response.status;
    error.data = data;
    error.requestId = response.headers.get("x-request-id");
    throw error;
  }
  return { response, data };
}
