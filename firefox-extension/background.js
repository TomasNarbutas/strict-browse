const BASE_URL = "http://127.0.0.1:17543";
let cachedConfig = { mode: "strict", navigation_blocked_hosts: [] };
let refreshing = null;
const mediaUrls = ["*://*.googlevideo.com/*", "*://*.youtube.com/videoplayback*",
  "*://*.youtube.com/youtubei/v1/player*", "*://*.youtube-nocookie.com/youtubei/v1/player*",
  "*://*.youtube-nocookie.com/videoplayback*", "*://youtubei.googleapis.com/*"];

async function jsonRequest(path, options = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 3000);
  try {
    const response = await fetch(`${BASE_URL}${path}`, { ...options, cache: "no-store", signal: controller.signal });
    if (!response.ok) throw new Error(`Service returned ${response.status}`);
    return await response.json();
  } finally { clearTimeout(timer); }
}

function notify(tabId) {
  return browser.tabs.sendMessage(tabId, { type: "youtube-state", ...Playback.state(tabId) }).catch(() => {});
}

async function invalidate(tabIds) {
  await Promise.all(tabIds.map(async tabId => {
    notify(tabId);
    // A browser reload destroys buffered MediaSource/blob playback, even if page UX is removed.
    try { await browser.tabs.reload(tabId, { bypassCache: true }); } catch { /* Closed tab. */ }
  }));
}

function refreshConfig() {
  if (refreshing) return refreshing;
  refreshing = (async () => {
    let config = null;
    try {
      config = await jsonRequest("/config");
      if (config && ["free", "strict"].includes(config.mode) && Array.isArray(config.navigation_blocked_hosts)) cachedConfig = config;
    } catch { /* Media fails closed below. */ }
    await invalidate(Playback.configure(config));
  })().finally(() => { refreshing = null; });
  return refreshing;
}

function hostnameBlocked(hostname) {
  return (cachedConfig.navigation_blocked_hosts || []).some(host => typeof host === "string" && Youtube.url(`https://${host}`) &&
    (hostname === host || hostname.endsWith(`.${host}`)));
}

async function maybeCloseTab(tabId, value) {
  const parsed = Youtube.url(value);
  if (!parsed || !["http:", "https:"].includes(parsed.protocol) || Youtube.isYoutube(value)) return;
  if (cachedConfig.mode === "strict" && hostnameBlocked(parsed.hostname)) {
    await browser.tabs.remove(tabId).catch(() => {});
    return;
  }
  try {
    const data = await jsonRequest(`/check?host=${encodeURIComponent(parsed.hostname)}`);
    const tab = await browser.tabs.get(tabId);
    if (!data.allowed && tab.url === value) await browser.tabs.remove(tabId);
  } catch { /* Existing non-media navigation behavior; never used for playback. */ }
}

browser.webRequest.onBeforeRequest.addListener(details => {
  if (details.type === "main_frame") Playback.reset(details.tabId, Youtube.watchId(details.url));
  if (Youtube.isYoutube(details.url) && !Playback.unrestricted()) {
    const parsed = Youtube.url(details.url);
    if (details.type === "sub_frame") return { cancel: true };
    if (/^\/(shorts|embed|live)(\/|$)/.test(parsed.pathname)) {
      const id = Youtube.videoId(details.url);
      return id ? { redirectUrl: `https://www.youtube.com/watch?v=${id}` } : { cancel: true };
    }
    if (Youtube.watchId(details.url) && Playback.state(details.tabId).allowed) {
      try { Playback.capture(details, true); } catch { /* No stream grants if filtering fails. */ }
    }
    return {};
  }
  const parsed = Youtube.url(details.url);
  return cachedConfig.mode === "strict" && parsed && hostnameBlocked(parsed.hostname) ? { cancel: true } : {};
}, { urls: ["<all_urls>"], types: ["main_frame", "sub_frame"] }, ["blocking"]);

browser.webRequest.onBeforeRequest.addListener(Playback.request,
  { urls: mediaUrls, types: ["media", "xmlhttprequest", "other", "websocket"] }, ["blocking", "requestBody"]);

browser.webRequest.onBeforeRequest.addListener(details =>
  ["media", "xmlhttprequest", "other", "websocket"].includes(details.type) ? {} : { cancel: !Playback.unrestricted() },
  { urls: mediaUrls }, ["blocking"]);

browser.webRequest.onHeadersReceived.addListener(details => ({
  responseHeaders: [...(details.responseHeaders || []).filter(header =>
    !["cache-control", "expires"].includes(header.name.toLowerCase())),
  { name: "Cache-Control", value: "no-store" }],
}), { urls: [...mediaUrls, "*://*.youtube.com/watch*"], types: ["main_frame", "media", "xmlhttprequest", "other"] }, ["blocking", "responseHeaders"]);

async function navigation(details, history = false) {
  if (details.frameId !== 0) return;
  if (!Youtube.isYoutube(details.url)) {
    Playback.forget(details.tabId);
    await maybeCloseTab(details.tabId, details.url);
    return;
  }
  const id = Youtube.watchId(details.url);
  const previous = Playback.currentVideoId.get(details.tabId);
  if (history && (id !== previous || /^\/(shorts|embed|live)(\/|$)/.test(Youtube.url(details.url).pathname))) {
    Playback.reset(details.tabId);
    const extracted = Youtube.videoId(details.url);
    // Full document navigation prevents the previous video's buffered playback surviving an SPA transition.
    const target = extracted ? `https://www.youtube.com/watch?v=${extracted}` : details.url;
    if (/^\/shorts(?:\/|$)/.test(Youtube.url(details.url).pathname) && !extracted) {
      await browser.tabs.update(details.tabId, { url: "https://www.youtube.com/" });
    } else {
      await browser.tabs.update(details.tabId, { url: target });
    }
  } else if (previous === undefined) Playback.reset(details.tabId, id);
  await notify(details.tabId);
}

browser.webNavigation.onHistoryStateUpdated.addListener(details => { navigation(details, true).catch(() => {}); });
browser.webNavigation.onCommitted.addListener(details => { navigation(details).catch(() => {}); });
browser.webNavigation.onBeforeNavigate.addListener(details => {
  if (details.frameId === 0) Playback.reset(details.tabId);
});
browser.tabs.onRemoved.addListener(Playback.forget);
browser.tabs.onReplaced.addListener((_added, removed) => Playback.forget(removed));
browser.tabs.onUpdated.addListener((tabId, changeInfo, tab) => {
  if (changeInfo.url || changeInfo.status === "complete") maybeCloseTab(tabId, tab.url).catch(() => {});
});

browser.runtime.onMessage.addListener(async (message, sender) => {
  if (!sender.tab || sender.frameId !== 0 || !Youtube.isYoutube(sender.url)) return undefined;
  const tab = await browser.tabs.get(sender.tab.id);
  if (tab.url !== message?.url || sender.url !== tab.url) return { error: "Navigation changed; try again." };
  if (message.type === "youtube-location") {
    await navigation({ tabId: tab.id, frameId: 0, url: tab.url }, true);
    return Playback.state(tab.id);
  }
});

// Never restore capabilities from storage, tab duplication, or a previous extension session.
browser.tabs.query({}).then(async tabs => {
  for (const tab of tabs) if (Youtube.isYoutube(tab.url)) Playback.reset(tab.id);
  await refreshConfig();
  if (!Playback.fresh()) await invalidate([...Playback.currentVideoId.keys()]);
}).catch(() => {});
setInterval(refreshConfig, 15000);
setInterval(() => {
  if (!Playback.fresh()) invalidate(Playback.configure(null)).catch(() => {});
}, 1000);
