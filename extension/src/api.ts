type Settings = {
  apiUrl: string;
  webUrl: string;
  workspaceId: string;
  tracking: boolean;
};

export const defaults: Settings = {
  apiUrl: "http://127.0.0.1:8000",
  webUrl: "http://localhost:3000",
  workspaceId: "",
  tracking: true,
};

export type Workspace = { id: string; name: string; node_count: number };
export type TabPage = { id?: number; title: string; url: string; favicon: string };

export function isWebUrl(url?: string) {
  return !!url && /^https?:\/\//i.test(url);
}

export function samePage(a: string, b: string) {
  const clean = (value: string) => {
    try {
      const url = new URL(value);
      return `${url.hostname.replace(/^www\./, "").toLowerCase()}${url.pathname.replace(/\/$/, "")}${url.search}`;
    } catch {
      return value.trim().toLowerCase();
    }
  };
  return clean(a) === clean(b);
}

async function request<T>(apiUrl: string, path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${apiUrl}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!response.ok) {
    let message = response.statusText || "Request failed";
    try {
      const body = await response.json();
      if (typeof body.detail === "string") message = body.detail;
    } catch {
      /* ignore */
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
  addPages: (apiUrl: string, id: string, pages: Array<TabPage & { notes?: string }>) =>
    request<unknown[]>(apiUrl, `/workspaces/${id}/nodes/bulk`, {
      method: "POST",
      body: JSON.stringify({
        pages: pages.map((page) => ({
          title: page.title,
          url: page.url,
          favicon: page.favicon,
          notes: page.notes ?? "",
        })),
      }),
    }),
  setTracking: (apiUrl: string, id: string, tracking_enabled: boolean) =>
    request<unknown>(apiUrl, `/workspaces/${id}/session`, {
      method: "PATCH",
      body: JSON.stringify({ tracking_enabled }),
    }),
};

export function loadSettings(): Promise<Settings> {
  return new Promise((resolve) => {
    chrome.storage.local.get(defaults, (stored) => {
      resolve({ ...defaults, ...stored } as Settings);
    });
  });
}

export function saveSettings(patch: Partial<Settings>) {
  return chrome.storage.local.set(patch);
}
