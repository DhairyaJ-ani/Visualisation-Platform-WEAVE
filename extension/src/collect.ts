import { isWebUrl, type CapturedPage } from "./api";

const PAGE_ORIGINS = ["http://*/*", "https://*/*"];

/** Hosts that are almost never research sources. They start unchecked in the tab list. */
const NOISE = [
  "youtube.com", "youtu.be", "facebook.com", "instagram.com", "twitter.com", "x.com", "tiktok.com", "netflix.com",
  "twitch.tv", "mail.google.com", "outlook.live.com", "outlook.office.com", "web.whatsapp.com", "discord.com",
  "accounts.google.com", "calendar.google.com", "localhost", "127.0.0.1", "chromewebstore.google.com",
];

export function isLikelyResearch(url: string) {
  try {
    const parsed = new URL(url);
    const host = parsed.hostname.replace(/^www\./, "");
    if (host === "google.com" && parsed.pathname.startsWith("/search")) return false;
    return !NOISE.some((item) => host === item || host.endsWith(`.${item}`));
  } catch {
    return false;
  }
}

export function hasPagePermission(): Promise<boolean> {
  return new Promise((resolve) => chrome.permissions.contains({ origins: PAGE_ORIGINS }, (ok) => resolve(Boolean(ok))));
}

/** Must be called straight from a click handler. */
export function requestPagePermission(): Promise<boolean> {
  return new Promise((resolve) => chrome.permissions.request({ origins: PAGE_ORIGINS }, (ok) => resolve(Boolean(ok))));
}

type Extracted = { heading: string; description: string; text: string; selected: string; published: string; extLinks: number; hasRefs: boolean };

/**
 * Runs inside the page. Self-contained on purpose: it is serialised by chrome.scripting.
 * It reads visible article text only. Input values, password fields, cookies and storage are never read,
 * and a page containing a password field is treated as a login page and yields no text.
 */
function extractInPage(): Extracted {
  const meta = (selector: string) => (document.querySelector<HTMLMetaElement>(selector)?.content || "").trim();
  const heading = (document.querySelector("h1")?.textContent || "").trim().replace(/\s+/g, " ").slice(0, 200);
  const description = (meta('meta[name="description"]') || meta('meta[property="og:description"]')).slice(0, 500);
  const selected = (window.getSelection()?.toString() || "").trim().slice(0, 2000);
  const published = (
    meta('meta[property="article:published_time"]') || meta('meta[name="citation_publication_date"]') || meta('meta[name="date"]') ||
    meta('meta[itemprop="datePublished"]') || document.querySelector("time[datetime]")?.getAttribute("datetime") || ""
  ).slice(0, 25);
  const hosts = new Set<string>();
  document.querySelectorAll("article a[href], main a[href]").forEach((a) => {
    try {
      const u = new URL((a as HTMLAnchorElement).href);
      if (u.hostname !== location.hostname && /^https?:$/.test(u.protocol)) hosts.add(u.hostname);
    } catch { /* ignore malformed links */ }
  });
  const hasRefs = Boolean(document.querySelector(".references, #references, ol.references, [id*='bibliograph' i]")) ||
    Array.from(document.querySelectorAll("h2,h3")).some((h) => /^(references|bibliography|sources|citations|works cited|notes and references)$/i.test((h.textContent || "").trim()));
  const extLinks = hosts.size;
  if (document.querySelector('input[type="password"]')) return { heading, description, text: "", selected, published, extLinks, hasRefs };
  const root = document.querySelector("article") || document.querySelector("main") || document.querySelector('[role="main"]') || document.body;
  if (!root) return { heading, description, text: "", selected, published, extLinks, hasRefs };
  const clone = root.cloneNode(true) as HTMLElement;
  clone
    .querySelectorAll("script,style,noscript,nav,header,footer,aside,form,input,textarea,select,button,iframe,svg,canvas,[aria-hidden='true'],[hidden]")
    .forEach((node) => node.remove());
  const text = (clone.textContent || "").replace(/\s+/g, " ").trim().slice(0, 20000);
  return { heading, description, text, selected, published, extLinks, hasRefs };
}

/** Current playback position of the page's video, in seconds (runs in the page, reads nothing else). */
function videoTime(): number | null {
  const v = document.querySelector("video");
  return v && Number.isFinite(v.currentTime) ? Math.floor(v.currentTime) : null;
}

export async function currentVideoTime(tabId: number): Promise<number | null> {
  if (!(await hasPagePermission())) return null;
  try {
    const [r] = await chrome.scripting.executeScript({ target: { tabId }, func: videoTime });
    return (r?.result as number | null) ?? null;
  } catch {
    return null;
  }
}

export function basicPage(tab: chrome.tabs.Tab, source: CapturedPage["source"]): CapturedPage {
  return {
    title: tab.title || tab.url || "",
    url: tab.url || "",
    favicon: tab.favIconUrl || "",
    tab_id: tab.id,
    captured_at: new Date().toISOString(),
    source,
  };
}

export type CaptureOptions = { text: boolean; selection: boolean; source: CapturedPage["source"] };

/** Title, URL and favicon always; page text, heading, description and selection when permitted and allowed. */
export async function capturePage(tab: chrome.tabs.Tab, options: CaptureOptions): Promise<CapturedPage> {
  const page = basicPage(tab, options.source);
  if (tab.id == null || !isWebUrl(tab.url) || !(options.text || options.selection)) return page;
  if (!(await hasPagePermission())) return page;
  try {
    const [injection] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: extractInPage });
    const data = injection?.result as Extracted | undefined;
    if (!data) return page;
    if (data.heading) page.heading = data.heading;
    if (data.description) page.description = data.description;
    if (options.text && data.text) page.content_text = data.text;
    if (data.published) page.published = data.published;
    page.ext_links = data.extLinks;
    if (data.hasRefs) page.has_references = true;
    if (options.selection && data.selected) page.selected_text = data.selected;
  } catch {
    /* restricted page (Web Store, PDF viewer, discarded tab): keep metadata only */
  }
  return page;
}
