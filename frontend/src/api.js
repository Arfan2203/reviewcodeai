const API_BASE = import.meta.env.VITE_API_URL || "http://127.0.0.1:8000";

async function parseResponse(response) {
  const text = await response.text();
  let data;
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = { detail: text || "Unexpected server response" };
  }
  if (!response.ok) {
    throw new Error(data.detail || `Request failed with ${response.status}`);
  }
  return data;
}

export async function reviewPastedCode(payload) {
  const response = await fetch(`${API_BASE}/api/review/paste`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return parseResponse(response);
}

export async function reviewUploadedFile({ projectName, languagePreference, file }) {
  const formData = new FormData();
  formData.append("project_name", projectName || "Code Review");
  formData.append("language_preference", languagePreference || "auto");
  formData.append("file", file);
  const response = await fetch(`${API_BASE}/api/review/upload`, {
    method: "POST",
    body: formData,
  });
  return parseResponse(response);
}

export async function getReviews() {
  const response = await fetch(`${API_BASE}/api/reviews`);
  return parseResponse(response);
}

export async function getReview(id) {
  const response = await fetch(`${API_BASE}/api/reviews/${id}`);
  return parseResponse(response);
}

export async function clearReviews() {
  const response = await fetch(`${API_BASE}/api/reviews`, { method: "DELETE" });
  return parseResponse(response);
}

export async function askReview(id, question) {
  const response = await fetch(`${API_BASE}/api/reviews/${id}/ask`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question }),
  });
  return parseResponse(response);
}

export function downloadUrl(id, artifact) {
  return `${API_BASE}/api/reviews/${id}/download/${artifact}`;
}
