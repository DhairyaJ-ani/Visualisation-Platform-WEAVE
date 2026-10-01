export type Settings = {
  apiUrl: string;
  webUrl: string;
  workspaceId: string;
  tracking: boolean;
  autoCollect: boolean;
  includeText: boolean;
};

export const defaults: Settings = {
  apiUrl: "http://127.0.0.1:8000",
  webUrl: "http://localhost:3000",
  workspaceId: "",
  tracking: true,
  autoCollect: true,
  includeText: true,
};

export type Workspace = { id: string; name: string; node_count: number };

/** What the extension sends. Never form values, cookies or credentials. */
export type CapturedPage = {
  title: string;
  url: string;
  favicon: string;
  tab_id?: number;
  description?: string;
  heading?: string;
  content_text?: string;
  selected_text?: string;
  notes?: string;
  published?: string;
  ext_links?: number;
  has_references?: boolean;
  moment_seconds?: number;
  captured_at: string;
  source: "extension" | "auto" | "context-menu";
};

export type SavedPage = { id: string; url: string; title: string; existing: boolean };

export function isWebUrl(url?: string) {
  return !!url && /^https?:\/\//i.test(url);
}

/** Same identity the backend uses: host (no www) + path (no trailing slash) + query. Scheme and fragment ignored. */
export type Kind = "webpage" | "youtube" | "pdf" | "github" | "arxiv";
export const KIND_LABEL: Record<Kind, string> = { webpage: "Web", youtube: "Video", pdf: "PDF", github: "Repo", arxiv: "Paper" };
const GH_RESERVED = new Set(["features", "settings", "topics", "marketplace", "pricing", "login", "signup", "explore", "notifications", "pulls", "issues", "sponsors", "orgs", "about", "search", "collections", "trending", "apps", "new"]);

/** Mirrors backend/app/smart/detect.py: type plus a canonical identity, so one source is one node. */
export function identify(value: string): { kind: Kind; key: string } {
  try {
    const url = new URL(value);
    const host = url.hostname.replace(/^www\./, "").toLowerCase();
    const parts = url.pathname.split("/").filter(Boolean);
    const id11 = /^[A-Za-z0-9_-]{11}$/;
    let video: string | null = null;
    if (host === "youtu.be") video = parts[0] ?? null;
    else if (["youtube.com", "m.youtube.com", "music.youtube.com"].includes(host)) {
      if (url.pathname === "/watch") video = url.searchParams.get("v");
      else if (["shorts", "embed", "live", "v"].includes(parts[0]) && parts[1]) video = parts[1];
    }
    if (video && id11.test(video)) return { kind: "youtube", key: `youtube:${video}` };
    if (host === "arxiv.org" || host === "export.arxiv.org") {
      const m = url.pathname.match(/^\/(?:abs|pdf|html)\/(.+?)(?:\.pdf)?\/?$/);
      const id = m?.[1].match(/^(\d{4}\.\d{4,5})(?:v\d+)?$/) ?? m?.[1].match(/^([a-z-]+(?:\.[A-Z]{2})?\/\d{7})(?:v\d+)?$/);
      if (id) return { kind: "arxiv", key: `arxiv:${id[1].toLowerCase()}` };
    }
    if (host === "github.com" && parts.length >= 2 && !GH_RESERVED.has(parts[0].toLowerCase()))
      return { kind: "github", key: `github:${parts[0].toLowerCase()}/${parts[1].replace(/\.git$/, "").toLowerCase()}` };
    if (url.pathname.toLowerCase().endsWith(".pdf")) return { kind: "pdf", key: `pdf:${host}${url.pathname.replace(/\/$/, "")}${url.search}` };
    return { kind: "webpage", key: `${host}${url.pathname.replace(/\/$/, "")}${url.search}` };
  } catch {
    return { kind: "webpage", key: value.trim().toLowerCase() };
  }
}

export function pageKey(value: string) {
  return identify(value).key;
}

async function request<T>(apiUrl: string, path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${apiUrl.replace(/\/$/, "")}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!response.ok) {
    let message = response.statusText || "Request failed";
    try {
      const body = await response.json();
      if (typeof body.detail === "string") message = body.detail;
    } catch {
      /* no JSON body */
    }
    throw new Error(message);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export const api = {
  workspaces: (apiUrl: string) => request<Workspace[]>(apiUrl, "/workspaces"),
  createWorkspace: (apiUrl: string, name: string) =>
    request<Workspace>(apiUrl, "/workspaces", { method: "POST", body: JSON.stringify({ name }) }),
  workspace: (apiUrl: string, id: string) =>
    request<{ session: { tracking_enabled: boolean }; nodes: { url: string; title: string }[] }>(apiUrl, `/workspaces/${id}`),
  addPages: (apiUrl: string, id: string, pages: CapturedPage[]) =>
    request<SavedPage[]>(apiUrl, `/workspaces/${id}/nodes/bulk`, { method: "POST", body: JSON.stringify({ pages }) }),
  setTracking: (apiUrl: string, id: string, tracking_enabled: boolean) =>
    request<unknown>(apiUrl, `/workspaces/${id}/session`, { method: "PATCH", body: JSON.stringify({ tracking_enabled }) }),
};

export function loadSettings(): Promise<Settings> {
  return new Promise((resolve) => {
    chrome.storage.local.get(defaults, (stored) => resolve({ ...defaults, ...stored } as Settings));
  });
}

export function saveSettings(patch: Partial<Settings>) {
  return chrome.storage.local.set(patch);
}

export function applyBadge(tracking: boolean) {
  chrome.action.setBadgeText({ text: tracking ? "ON" : "OFF" });
  chrome.action.setBadgeBackgroundColor({ color: tracking ? "#16a34a" : "#6b7280" });
}
