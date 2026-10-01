const DEFAULT_API = "http://127.0.0.1:8000";

function isWeb(url?: string) {
  return !!url && /^https?:\/\//i.test(url);
}

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({
      id: "add-page",
      title: "Add page to Poyon research",
      contexts: ["page"],
    });
  });
});

chrome.contextMenus.onClicked.addListener((info, tab) => {
  if (info.menuItemId !== "add-page" || !tab?.url || !isWeb(tab.url)) return;
  void chrome.storage.local.get(["apiUrl", "workspaceId", "tracking"], async (stored) => {
    const tracking = stored.tracking !== false;
    if (!tracking) {
      chrome.action.setBadgeText({ text: "OFF" });
      chrome.action.setBadgeBackgroundColor({ color: "#6e4b32" });
      return;
    }
    const workspaceId = stored.workspaceId as string | undefined;
    const apiUrl = (stored.apiUrl as string | undefined) || DEFAULT_API;
    if (!workspaceId) {
      chrome.action.setBadgeText({ text: "!" });
      chrome.action.setBadgeBackgroundColor({ color: "#6e4b32" });
      return;
    }
    try {
      const response = await fetch(`${apiUrl}/workspaces/${workspaceId}/nodes`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: tab.title || "",
          url: tab.url,
          favicon: tab.favIconUrl || "",
        }),
      });
      chrome.action.setBadgeText({ text: response.ok ? "OK" : "ERR" });
      chrome.action.setBadgeBackgroundColor({ color: response.ok ? "#3d4a22" : "#6e3232" });
      setTimeout(() => chrome.action.setBadgeText({ text: "" }), 1600);
    } catch {
      chrome.action.setBadgeText({ text: "ERR" });
    }
  });
});
