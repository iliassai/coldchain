import type {
  Comment,
  HistoryRow,
  Incident,
  IncidentStatus,
  Page,
  Refrigerator,
  Timeline,
  User,
} from "./types";

const BASE = "/api/v1";

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

function cookie(name: string): string {
  const match = document.cookie.match(new RegExp(`(?:^|; )${name}=([^;]*)`));
  return match ? decodeURIComponent(match[1]) : "";
}

function messageFrom(data: unknown): string {
  if (typeof data === "string" && data.trim()) return data;
  if (data && typeof data === "object") {
    const record = data as Record<string, unknown>;
    if (typeof record.detail === "string") return record.detail;
    const parts = Object.entries(record).map(([key, value]) => {
      const text = Array.isArray(value) ? value.join(" ") : String(value);
      return key === "non_field_errors" ? text : `${key}: ${text}`;
    });
    if (parts.length) return parts.join(" ");
  }
  return "Une erreur est survenue.";
}

async function ensureCsrf() {
  if (cookie("csrftoken")) return;
  const response = await fetch(`${BASE}/auth/csrf/`, { credentials: "same-origin" });
  if (!response.ok) throw new ApiError(response.status, "Impossible d'obtenir le jeton CSRF.");
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const method = (options.method ?? "GET").toUpperCase();
  const headers = new Headers(options.headers);

  if (method !== "GET" && method !== "HEAD") {
    await ensureCsrf();
    headers.set("X-CSRFToken", cookie("csrftoken"));
  }
  if (options.body) headers.set("Content-Type", "application/json");

  const response = await fetch(`${BASE}${path}`, {
    credentials: "same-origin",
    ...options,
    headers,
  });

  if (response.status === 204) return undefined as T;

  const text = await response.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }

  if (!response.ok) throw new ApiError(response.status, messageFrom(data));
  return data as T;
}

function historyQuery(refrigeratorId: string, from: string, to: string) {
  const params = new URLSearchParams({ from, to, page_size: "100" });
  return `/refrigerators/${refrigeratorId}/measurements/?${params}`;
}

export const api = {
  csrf: () => request<{ csrfToken: string }>("/auth/csrf/"),
  login: (email: string, password: string) =>
    request<User>("/auth/login/", { method: "POST", body: JSON.stringify({ email, password }) }),
  logout: () => request<void>("/auth/logout/", { method: "POST" }),
  me: () => request<User>("/users/me/"),

  refrigerators: () => request<Page<Refrigerator>>("/refrigerators/?page_size=100"),
  refrigerator: (id: string) => request<Refrigerator>(`/refrigerators/${id}/`),
  history: (id: string, from: string, to: string) =>
    request<Page<HistoryRow>>(historyQuery(id, from, to)),

  incidents: (status: IncidentStatus) =>
    request<Page<Incident>>(`/incidents/?status=${status}&page_size=100`),
  incident: (id: string) => request<Incident>(`/incidents/${id}/`),
  timeline: (id: string) => request<Timeline>(`/incidents/${id}/timeline/`),

  acknowledge: (notificationId: string) =>
    request(`/notifications/${notificationId}/acknowledgements/`, { method: "POST" }),
  comment: (notificationId: string, body: string) =>
    request<Comment>(`/notifications/${notificationId}/comments/`, {
      method: "POST",
      body: JSON.stringify({ body }),
    }),
};
