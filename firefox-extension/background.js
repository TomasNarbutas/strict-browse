const CONFIG_URL = "http://127.0.0.1:17543/config";
const CHECK_URL = "http://127.0.0.1:17543/check";

let cachedConfig = { mode: "free" };

async function refreshConfig() {
  try {
    const res = await fetch(CONFIG_URL);
    if (res.ok) {
      cachedConfig = await res.json();
    }
  } catch (_err) {
    cachedConfig = { mode: "free" };
  }
}

async function isHostAllowed(hostname) {
  if (!hostname || cachedConfig.mode !== "strict") {
    return true;
  }
  try {
    const res = await fetch(`${CHECK_URL}?host=${encodeURIComponent(hostname)}`);
    if (!res.ok) {
      return true;
    }
    const data = await res.json();
    return data.allowed;
  } catch (_err) {
    return true;
  }
}

async function maybeCloseTab(tabId, url) {
  if (!url || url.startsWith("about:") || url.startsWith("moz-extension:")) {
    return;
  }
  let hostname = "";
  try {
    hostname = new URL(url).hostname;
  } catch (_err) {
    return;
  }
  const allowed = await isHostAllowed(hostname);
  if (!allowed) {
    browser.tabs.remove(tabId);
  }
}

browser.tabs.onUpdated.addListener((tabId, changeInfo, tab) => {
  if (changeInfo.url) {
    maybeCloseTab(tabId, changeInfo.url);
  } else if (changeInfo.status === "complete" && tab.url) {
    maybeCloseTab(tabId, tab.url);
  }
});

browser.webNavigation.onCommitted.addListener((details) => {
  if (details.frameId === 0) {
    maybeCloseTab(details.tabId, details.url);
  }
});

refreshConfig();
setInterval(refreshConfig, 15000);
