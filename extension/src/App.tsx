import { FormEvent, useEffect, useMemo, useState } from "react";
import { api, isWebUrl, loadSettings, samePage, saveSettings, type TabPage, type Workspace } from "./api";

type TabInfo = TabPage & { id: number };

export function App() {
  const [apiUrl, setApiUrl] = useState("http://127.0.0.1:8000");
  const [webUrl, setWebUrl] = useState("http://localhost:3000");
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [workspaceId, setWorkspaceId] = useState("");
  const [tracking, setTracking] = useState(true);
  const [current, setCurrent] = useState<TabInfo | null>(null);
  const [tabs, setTabs] = useState<TabInfo[]>([]);
  const [picked, setPicked] = useState<number[]>([]);
  const [note, setNote] = useState("");
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const [creating, setCreating] = useState(false);
  const [name, setName] = useState("");
  const [existingUrls, setExistingUrls] = useState<string[]>([]);

  const selectedTabs = useMemo(() => tabs.filter((tab) => picked.includes(tab.id)), [picked, tabs]);

  async function refresh(nextApi = apiUrl, nextWorkspace = workspaceId) {
    const list = await api.workspaces(nextApi);
    setWorkspaces(list);
    const chosen = list.some((item) => item.id === nextWorkspace) ? nextWorkspace : list[0]?.id ?? "";
    setWorkspaceId(chosen);
    await saveSettings({ workspaceId: chosen, apiUrl: nextApi });
    if (chosen) {
      const detail = await api.workspace(nextApi, chosen);
      setTracking(detail.session.tracking_enabled);
      setExistingUrls(detail.nodes.map((node) => node.url));
      await saveSettings({ tracking: detail.session.tracking_enabled });
      applyBadge(detail.session.tracking_enabled);
    }
    return chosen;
  }

  useEffect(() => {
    void (async () => {
      if (!chrome?.tabs) {
        setError("Open this popup from the Poyon extension.");
        return;
      }
      const settings = await loadSettings();
      setApiUrl(settings.apiUrl);
      setWebUrl(settings.webUrl);
      setWorkspaceId(settings.workspaceId);
      const [active] = await chrome.tabs.query({ active: true, currentWindow: true });
      if (active?.id && isWebUrl(active.url)) {
        setCurrent({ id: active.id, title: active.title || active.url || "", url: active.url || "", favicon: active.favIconUrl || "" });
      }
      const open = await chrome.tabs.query({ currentWindow: true });
      const web = open.filter((tab): tab is chrome.tabs.Tab & { id: number; url: string } => !!tab.id && isWebUrl(tab.url));
      setTabs(web.map((tab) => ({ id: tab.id, title: tab.title || tab.url, url: tab.url, favicon: tab.favIconUrl || "" })));
      setPicked(web.map((tab) => tab.id));
      try {
        await refresh(settings.apiUrl, settings.workspaceId);
        setError("");
      } catch {
        setError("Cannot reach the API. Start it on port 8000.");
      }
    })();
  }, []);

  async function addPages(pages: TabPage[], withNote = false) {
    if (!tracking) {
      setError("Tracking is paused. Resume it to collect pages.");
      return;
    }
    if (!workspaceId) {
      setError("Create or choose a workspace first.");
      return;
    }
    const fresh = pages.filter((page) => !existingUrls.some((url) => samePage(url, page.url)));
    const skipped = pages.length - fresh.length;
    if (fresh.length === 0) {
      setStatus(skipped ? "Those pages are already in this workspace." : "Nothing to add.");
      return;
    }
    await api.addPages(
      apiUrl,
      workspaceId,
      fresh.map((page) => ({ ...page, notes: withNote ? note.trim() : "" })),
    );
    setExistingUrls((urls) => [...urls, ...fresh.map((page) => page.url)]);
    if (withNote) setNote("");
    setStatus(`Added ${fresh.length} page${fresh.length === 1 ? "" : "s"}${skipped ? `, skipped ${skipped} already saved` : ""}.`);
    setError("");
  }

  async function onCreate(event: FormEvent) {
    event.preventDefault();
    if (!name.trim()) return;
    const created = await api.createWorkspace(apiUrl, name.trim());
    setName("");
    setCreating(false);
    await refresh(apiUrl, created.id);
    setStatus(`Created ${created.name}`);
  }

  return (
    <div className="app">
      <div className="top">
        <div className="mark">
          <span className={tracking ? "dot" : "dot off"} />
          Poyon
        </div>
        <span className="muted">{tracking ? "Tracking on" : "Tracking paused"}</span>
      </div>

      <label className="block" htmlFor="workspace">Workspace</label>
      <select
        id="workspace"
        value={workspaceId}
        onChange={(event) => {
          const id = event.target.value;
          setWorkspaceId(id);
          void saveSettings({ workspaceId: id });
          void refresh(apiUrl, id).catch(() => setError("Cannot reach the API."));
        }}
      >
        <option value="">Choose a workspace</option>
        {workspaces.map((workspace) => (
          <option key={workspace.id} value={workspace.id}>
            {workspace.name} ({workspace.node_count})
          </option>
        ))}
      </select>
      {creating ? (
        <form onSubmit={onCreate}>
          <label className="block" htmlFor="new-name">New workspace</label>
          <input id="new-name" value={name} onChange={(event) => setName(event.target.value)} placeholder="College project" />
          <div className="actions">
            <button className="primary" type="submit">Create</button>
            <button type="button" onClick={() => setCreating(false)}>Cancel</button>
          </div>
        </form>
      ) : (
        <div className="actions">
          <button type="button" onClick={() => setCreating(true)}>New workspace</button>
          <button
            type="button"
            onClick={() => {
              const next = !tracking;
              setTracking(next);
              applyBadge(next);
              void saveSettings({ tracking: next });
              if (workspaceId) void api.setTracking(apiUrl, workspaceId, next);
              setStatus(next ? "Tracking resumed." : "Tracking paused. Pages will not be collected.");
            }}
          >
            {tracking ? "Pause tracking" : "Resume tracking"}
          </button>
        </div>
      )}

      <section className="current">
        <p className="muted">Current tab</p>
        {current ? (
          <>
            <strong>{current.title}</strong>
            <span>{domainOf(current.url)}</span>
          </>
        ) : (
          <span>This tab cannot be collected.</span>
        )}
        <label className="block" htmlFor="note">Quick note</label>
        <textarea id="note" value={note} placeholder="Why this page matters" onChange={(event) => setNote(event.target.value)} />
        <div className="actions">
          <button className="primary" type="button" disabled={!current || !tracking} onClick={() => current && void addPages([current], true).catch((err) => setError(err.message))}>
            Add to research
          </button>
        </div>
      </section>

      <section className="tabs">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <p className="muted">Open tabs</p>
          <button type="button" onClick={() => setPicked(picked.length === tabs.length ? [] : tabs.map((tab) => tab.id))}>
            {picked.length === tabs.length ? "Clear" : "Select all"}
          </button>
        </div>
        {tabs.map((tab) => (
          <label className="tab" key={tab.id}>
            <input
              type="checkbox"
              checked={picked.includes(tab.id)}
              onChange={(event) =>
                setPicked((currentIds) => (event.target.checked ? [...currentIds, tab.id] : currentIds.filter((id) => id !== tab.id)))
              }
            />
            <span>
              <strong style={{ display: "block", fontSize: 13 }}>{tab.title}</strong>
              <span>{domainOf(tab.url)}</span>
            </span>
          </label>
        ))}
        <div className="actions">
          <button className="primary" type="button" disabled={selectedTabs.length === 0 || !tracking} onClick={() => void addPages(selectedTabs).catch((err) => setError(err.message))}>
            Add selected ({selectedTabs.length})
          </button>
        </div>
      </section>

      <div className="actions">
        <button
          type="button"
          disabled={!workspaceId}
          onClick={() => chrome.tabs.create({ url: `${webUrl.replace(/\/$/, "")}/w/${workspaceId}` })}
        >
          View graph
        </button>
      </div>
      <p className={error ? "status error" : "status"}>{error || status}</p>
      <details>
        <summary>Connection</summary>
        <label className="block" htmlFor="api">API</label>
        <input
          id="api"
          value={apiUrl}
          onChange={(event) => setApiUrl(event.target.value)}
          onBlur={() => {
            void saveSettings({ apiUrl });
            void refresh(apiUrl, workspaceId).catch(() => setError("Cannot reach the API."));
          }}
        />
        <label className="block" htmlFor="web">Workspace site</label>
        <input id="web" value={webUrl} onChange={(event) => setWebUrl(event.target.value)} onBlur={() => void saveSettings({ webUrl })} />
      </details>
    </div>
  );
}

function domainOf(url: string) {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
}

function applyBadge(enabled: boolean) {
  chrome.action.setBadgeText({ text: enabled ? "" : "OFF" });
  chrome.action.setBadgeBackgroundColor({ color: "#6e4b32" });
}
