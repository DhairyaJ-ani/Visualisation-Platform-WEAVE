import { FormEvent, useEffect, useMemo, useState } from "react";
import { KIND_LABEL, api, applyBadge, identify, isWebUrl, loadSettings, pageKey, saveSettings, type CapturedPage, type Workspace } from "./api";
import { capturePage, currentVideoTime, hasPagePermission, isLikelyResearch, requestPagePermission } from "./collect";

type OpenTab = { id: number; windowId: number; title: string; url: string; favicon: string; active: boolean; tab: chrome.tabs.Tab };

export function App() {
  const [apiUrl, setApiUrl] = useState("http://127.0.0.1:8000");
  const [webUrl, setWebUrl] = useState("http://localhost:3000");
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [workspaceId, setWorkspaceId] = useState("");
  const [tracking, setTracking] = useState(true);
  const [autoCollect, setAutoCollect] = useState(false);
  const [includeText, setIncludeText] = useState(true);
  const [tabs, setTabs] = useState<OpenTab[]>([]);
  const [picked, setPicked] = useState<number[]>([]);
  const [saved, setSaved] = useState<string[]>([]);
  const [note, setNote] = useState("");
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [creating, setCreating] = useState(false);
  const [name, setName] = useState("");

  const savedKeys = useMemo(() => new Set(saved.map(pageKey)), [saved]);
  const current = tabs.find((tab) => tab.active);
  const selectedTabs = tabs.filter((tab) => picked.includes(tab.id));
  const relevantTabs = tabs.filter((tab) => isLikelyResearch(tab.url));
  const workspace = workspaces.find((item) => item.id === workspaceId);

  async function refresh(nextApi = apiUrl, preferred = workspaceId) {
    const list = await api.workspaces(nextApi);
    setWorkspaces(list);
    const chosen = list.some((item) => item.id === preferred) ? preferred : (list[0]?.id ?? "");
    setWorkspaceId(chosen);
    await saveSettings({ workspaceId: chosen, apiUrl: nextApi });
    if (chosen) {
      const detail = await api.workspace(nextApi, chosen);
      setSaved(detail.nodes.map((node) => node.url));
      setTracking(detail.session.tracking_enabled);
      await saveSettings({ tracking: detail.session.tracking_enabled });
      applyBadge(detail.session.tracking_enabled);
    } else {
      setSaved([]);
    }
    return chosen;
  }

  useEffect(() => {
    void (async () => {
      if (typeof chrome === "undefined" || !chrome.tabs) {
        setError("Open this popup from the Weave extension.");
        return;
      }
      const settings = await loadSettings();
      setApiUrl(settings.apiUrl);
      setWebUrl(settings.webUrl);
      setWorkspaceId(settings.workspaceId);
      setTracking(settings.tracking);
      setAutoCollect(settings.autoCollect);
      setIncludeText(settings.includeText);
      const [activeTab] = await chrome.tabs.query({ active: true, currentWindow: true });
      const all = await chrome.tabs.query({});
      const open = all
        .filter((tab): tab is chrome.tabs.Tab & { id: number; url: string } => tab.id != null && isWebUrl(tab.url))
        .map((tab) => ({
          id: tab.id,
          windowId: tab.windowId,
          title: tab.title || tab.url,
          url: tab.url,
          favicon: tab.favIconUrl || "",
          active: tab.id === activeTab?.id,
          tab,
        }))
        .sort((a, b) => Number(b.active) - Number(a.active) || a.windowId - b.windowId);
      setTabs(open);
      let existing: string[] = [];
      try {
        await refresh(settings.apiUrl, settings.workspaceId);
        setError("");
        const chosen = (await loadSettings()).workspaceId;
        if (chosen) existing = (await api.workspace(settings.apiUrl, chosen)).nodes.map((node) => node.url);
      } catch {
        setError("Cannot reach the Weave API. Start the backend on port 8000.");
      }
      const keys = new Set(existing.map(pageKey));
      const fresh = open.filter((tab) => isLikelyResearch(tab.url) && !keys.has(pageKey(tab.url)));
      setPicked(fresh.map((tab) => tab.id));
      // Relevant tabs are added without waiting for a click while tracking and auto-add are on.
      const live = await loadSettings();
      if (live.tracking && live.autoCollect && live.workspaceId && fresh.length > 0 && existing !== null) {
        try {
          const text = live.includeText && (await hasPagePermission());
          const pages: CapturedPage[] = [];
          for (const item of fresh) pages.push(await capturePage(item.tab, { text, selection: false, source: "auto" }));
          const result = await api.addPages(settings.apiUrl, live.workspaceId, pages);
          setSaved((urls) => [...urls, ...result.map((r) => r.url)]);
          setPicked([]);
          setStatus(`Auto-added ${result.filter((r) => !r.existing).length} relevant tab(s). The graph groups them by topic.`);
          setWorkspaces(await api.workspaces(settings.apiUrl));
        } catch {
          /* the manual buttons still work */
        }
      }
    })();
  }, []);

  async function collect(list: OpenTab[], opts: { withNote?: boolean; selection?: boolean } = {}) {
    if (!workspaceId) return setError("Create or choose a workspace first.");
    if (list.length === 0) return setStatus("Nothing selected.");
    setBusy(true);
    setError("");
    try {
      let text = includeText;
      if (text && !(await hasPagePermission())) {
        text = await requestPagePermission();
        if (!text) {
          setIncludeText(false);
          void saveSettings({ includeText: false });
          setStatus("Page text needs permission. Saving titles and links only.");
        }
      }
      const pages: CapturedPage[] = [];
      for (const item of list) {
        const page = await capturePage(item.tab, { text, selection: Boolean(opts.selection), source: "extension" });
        if (opts.withNote && note.trim()) page.notes = note.trim();
        pages.push(page);
      }
      const result = await api.addPages(apiUrl, workspaceId, pages);
      const created = result.filter((item) => !item.existing).length;
      const updated = result.length - created;
      setSaved((urls) => [...urls, ...result.map((item) => item.url)]);
      setPicked((ids) => ids.filter((id) => !list.some((item) => item.id === id)));
      if (opts.withNote) setNote("");
      const withText = pages.filter((page) => page.content_text).length;
      setStatus(
        `${created ? `Added ${created} new page${created === 1 ? "" : "s"}` : "No new pages"}` +
          `${updated ? `${created ? ", " : ". "}${updated} already in ${workspace?.name ?? "this workspace"} (updated, not duplicated)` : ""}` +
          `${withText ? ` · text captured for ${withText}` : ""}.`,
      );
      setWorkspaces(await api.workspaces(apiUrl));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not reach the API.");
    } finally {
      setBusy(false);
    }
  }

  async function saveMoment() {
    if (!current || !workspaceId) return;
    const t = await currentVideoTime(current.id);
    if (t == null) return setError("Could not read the video time. Allow page access first (Save readable page text).");
    const page = await capturePage(current.tab, { text: false, selection: false, source: "extension" });
    page.moment_seconds = t;
    try {
      await api.addPages(apiUrl, workspaceId, [page]);
      setStatus(`Saved moment at ${Math.floor(t / 60)}:${String(t % 60).padStart(2, "0")}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save the moment");
    }
  }

  async function onCreate(event: FormEvent) {
    event.preventDefault();
    if (!name.trim()) return;
    try {
      const created = await api.createWorkspace(apiUrl, name.trim());
      setName("");
      setCreating(false);
      await refresh(apiUrl, created.id);
      setStatus(`Created “${created.name}” and selected it.`);
    } catch {
      setError("Could not create the workspace.");
    }
  }

  async function toggleTracking() {
    const next = !tracking;
    setTracking(next);
    applyBadge(next);
    await saveSettings({ tracking: next });
    if (workspaceId) void api.setTracking(apiUrl, workspaceId, next).catch(() => undefined);
    setStatus(next ? "Research tracking is on." : "Tracking paused. Nothing is collected automatically; manual adds still work.");
  }

  return (
    <div className="app">
      <header className="top">
        <div className="mark">
          <span className="logo">P</span>
          Weave
        </div>
        <span className={tracking ? "pill on" : "pill off"} role="status">
          <i />
          Research tracking {tracking ? "ON" : "paused"}
        </span>
      </header>

      <label className="block" htmlFor="workspace">Active workspace</label>
      <div className="row">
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
          {workspaces.map((item) => (
            <option key={item.id} value={item.id}>
              {item.name} ({item.node_count})
            </option>
          ))}
        </select>
        <button type="button" onClick={() => setCreating((value) => !value)} aria-label="New workspace">＋</button>
      </div>
      {creating && (
        <form onSubmit={onCreate} className="row" style={{ marginTop: 8 }}>
          <input value={name} onChange={(event) => setName(event.target.value)} placeholder="Workspace name" aria-label="New workspace name" autoFocus />
          <button className="primary" type="submit">Create</button>
        </form>
      )}

      <button className="graph" type="button" disabled={!workspaceId} onClick={() => chrome.tabs.create({ url: `${webUrl.replace(/\/$/, "")}/w/${workspaceId}` })}>
        View graph →
      </button>

      <section className="card">
        <p className="eyebrow">Current tab</p>
        {current ? (
          <div className="tab-line">
            <Favicon src={current.favicon} />
            <span><strong>{current.title}</strong><small>{domainOf(current.url)}{savedKeys.has(pageKey(current.url)) ? " · already saved" : ""}</small></span>
          </div>
        ) : (
          <small>This tab cannot be collected.</small>
        )}
        <textarea value={note} placeholder="Why this page matters (optional note)" aria-label="Quick note" onChange={(event) => setNote(event.target.value)} />
        <div className="row">
          <button className="primary" type="button" disabled={!current || busy || !workspaceId} onClick={() => current && void collect([current], { withNote: true, selection: true })}>
            Add current tab
          </button>
          {current && identify(current.url).kind === "youtube" && (
            <button type="button" disabled={busy || !workspaceId} onClick={() => void saveMoment()}>Save this moment</button>
          )}
          <button type="button" disabled={!current || busy || !workspaceId} title="Saves the text you highlighted on the page as a quote that reopens at that passage" onClick={() => current && void collect([current], { selection: true })}>
            Save selection as quote
          </button>
        </div>
        <small className="hint">A highlighted passage becomes a quote; clicking it later reopens the page at that passage.</small>
      </section>

      <section className="card">
        <div className="row between">
          <p className="eyebrow">Open tabs · {tabs.length}</p>
          <span className="links">
            <button type="button" className="link" onClick={() => setPicked(relevantTabs.map((tab) => tab.id))}>Relevant</button>
            <button type="button" className="link" onClick={() => setPicked(picked.length === tabs.length ? [] : tabs.map((tab) => tab.id))}>
              {picked.length === tabs.length ? "None" : "All"}
            </button>
          </span>
        </div>
        <div className="tablist">
          {tabs.map((tab) => (
            <label className="tab" key={tab.id}>
              <input
                type="checkbox"
                checked={picked.includes(tab.id)}
                onChange={(event) => setPicked((ids) => (event.target.checked ? [...ids, tab.id] : ids.filter((id) => id !== tab.id)))}
              />
              <Favicon src={tab.favicon} />
              <span>
                <strong>{tab.title}</strong>
                <small>
                  <span className="badge">{KIND_LABEL[identify(tab.url).kind]}</span> {domainOf(tab.url)}{savedKeys.has(pageKey(tab.url)) ? " · already in workspace" : ""}
                </small>
              </span>
            </label>
          ))}
          {tabs.length === 0 && <small>No http(s) tabs are open.</small>}
        </div>
        <div className="row">
          <button className="primary" type="button" disabled={busy || selectedTabs.length === 0 || !workspaceId} onClick={() => void collect(selectedTabs)}>
            Add selected ({selectedTabs.length})
          </button>
          <button type="button" disabled={busy || relevantTabs.length === 0 || !workspaceId} onClick={() => void collect(relevantTabs)}>
            Add all relevant ({relevantTabs.length})
          </button>
        </div>
      </section>

      <section className="card options">
        <button type="button" className="switch" onClick={toggleTracking}>{tracking ? "Pause tracking" : "Resume tracking"}</button>
        <label>
          <input
            type="checkbox"
            checked={includeText}
            onChange={async (event) => {
              const on = event.target.checked;
              if (on && !(await requestPagePermission())) {
                setStatus("Page text needs permission. Titles and links only.");
                return;
              }
              setIncludeText(on);
              void saveSettings({ includeText: on });
            }}
          />
          Save readable page text (powers search and AI)
        </label>
        <label>
          <input
            type="checkbox"
            checked={autoCollect}
            disabled={!tracking}
            onChange={(event) => {
              setAutoCollect(event.target.checked);
              void saveSettings({ autoCollect: event.target.checked });
            }}
          />
          Add relevant tabs automatically, including pages I browse (only while tracking is on)
        </label>
        <small className="hint">Never collected: passwords, form fields, cookies, or pages with a login form.</small>
      </section>

      <p className={error ? "status error" : "status"} role="status">{error || status}</p>

      <details>
        <summary>Connection</summary>
        <label className="block" htmlFor="api">API</label>
        <input
          id="api"
          value={apiUrl}
          onChange={(event) => setApiUrl(event.target.value)}
          onBlur={() => {
            void saveSettings({ apiUrl });
            void refresh(apiUrl, workspaceId).then(() => setError("")).catch(() => setError("Cannot reach the API."));
          }}
        />
        <label className="block" htmlFor="web">Workspace site</label>
        <input id="web" value={webUrl} onChange={(event) => setWebUrl(event.target.value)} onBlur={() => void saveSettings({ webUrl })} />
      </details>
    </div>
  );
}

function Favicon({ src }: { src: string }) {
  return src ? <img className="fav" src={src} alt="" width={16} height={16} /> : <i className="fav blank" />;
}

function domainOf(url: string) {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
}
