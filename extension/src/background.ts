import { applyBadge, isWebUrl, loadSettings, api, pageKey } from "./api";
import { capturePage, isLikelyResearch } from "./collect";

const recent = new Map<string, number>();
const COOLDOWN_MS = 5 * 60 * 1000;

async function syncBadge() {
  const settings = await loadSettings();
  applyBadge(settings.tracking);
}

chrome.runtime.onInstalled.addListener(() => {
  void syncBadge();
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({ id: "add-page", title: "Add page to Weave research", contexts: ["page"] });
    chrome.contextMenus.create({ id: "add-selection", title: "Add page with selected text to Weave", contexts: ["selection"] });
  });
});
chrome.runtime.onStartup.addListener(() => void syncBadge());

async function send(tab: chrome.tabs.Tab, source: "auto" | "context-menu", withSelection: boolean, selectionText = "") {
  const settings = await loadSettings();
  if (!settings.workspaceId || !isWebUrl(tab.url)) return false;
  const page = await capturePage(tab, { text: settings.includeText, selection: withSelection, source });
  // The right-click event carries the selected text itself, so it works without page-reading permission.
  if (selectionText.trim()) page.selected_text = selectionText.trim().slice(0, 2000);
  await api.addPages(settings.apiUrl, settings.workspaceId, [page]);
  return true;
}

function flash(text: string, color: string) {
  chrome.action.setBadgeText({ text });
  chrome.action.setBadgeBackgroundColor({ color });
  setTimeout(() => void syncBadge(), 1600);
}

// Right-click collection. Paused tracking stops it; the popup buttons stay available for deliberate adds.
chrome.contextMenus.onClicked.addListener((info, tab) => {
  if (!tab) return;
  void (async () => {
    const settings = await loadSettings();
    if (!settings.tracking) return flash("OFF", "#6b7280");
    if (!settings.workspaceId) return flash("!", "#d97706");
    try {
      await send(tab, "context-menu", info.menuItemId === "add-selection", info.selectionText ?? "");
      flash("OK", "#16a34a");
    } catch {
      flash("ERR", "#dc2626");
    }
  })();
});

// Automatic collection: only when tracking is ON *and* "Collect pages as I browse" is enabled in the popup.
chrome.tabs.onUpdated.addListener((_tabId, change, tab) => {
  if (change.status !== "complete" || !tab.active || !isWebUrl(tab.url) || !isLikelyResearch(tab.url!)) return;
  void (async () => {
    const settings = await loadSettings();
    if (!settings.tracking || !settings.autoCollect || !settings.workspaceId) return;
    const key = `${settings.workspaceId}|${pageKey(tab.url!)}`;
    const last = recent.get(key) ?? 0;
    if (Date.now() - last < COOLDOWN_MS) return;
    recent.set(key, Date.now());
    try {
      await send(tab, "auto", false);
    } catch {
      recent.delete(key);
    }
  })();
});

chrome.storage.onChanged.addListener((changes) => {
  if ("tracking" in changes) applyBadge(Boolean(changes.tracking.newValue));
});
