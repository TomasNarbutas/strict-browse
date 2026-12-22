/* Network-only capabilities, scoped to a tab AND its current document generation. */
const Playback = (() => {
  const currentVideoId = new Map();
  const generations = new Map();
  const grants = new Map();
  const filters = new Map();
  let config = null;
  let freshUntil = 0;
  const fresh = () => config !== null && Date.now() < freshUntil;
  const unrestricted = () => fresh() && config.youtube_mode === "off";
  const approved = id => fresh() && config.youtube_mode === "simple" && !!id && config.youtube_allowed_ids.includes(id);
  function reset(tabId, id = null) {
    currentVideoId.set(tabId, id);
    generations.set(tabId, (generations.get(tabId) || 0) + 1);
    grants.delete(tabId);
    for (const [requestId, entry] of filters) {
      if (entry.tabId !== tabId) continue;
      try { entry.filter.close(); } catch { /* Already closed. */ }
      filters.delete(requestId);
    }
  }
  function forget(tabId) {
    reset(tabId);
    currentVideoId.delete(tabId);
    generations.delete(tabId);
  }
  function state(tabId) {
    const id = currentVideoId.get(tabId) || null;
    return { id, allowed: unrestricted() || approved(id), available: fresh() };
  }
  function configure(next) {
    const previous = config;
    const wasFresh = fresh();
    const valid = next && ["free", "strict"].includes(next.mode) &&
      ["off", "simple", "curation", "blocked"].includes(next.youtube_mode) &&
      Array.isArray(next.youtube_allowed_ids) && next.youtube_allowed_ids.every(id => typeof id === "string" && Youtube.ID.test(id));
    config = valid ? next : null;
    freshUntil = valid ? Date.now() + 20000 : 0;
    const changed = (config !== null && !wasFresh) || JSON.stringify(previous) !== JSON.stringify(config);
    if (!changed) return [];
    const tabs = [...currentVideoId.keys()];
    tabs.forEach(tabId => reset(tabId));
    return tabs;
  }
  function eligible(details) {
    const id = currentVideoId.get(details.tabId);
    return details.tabId >= 0 && details.frameId === 0 && approved(id) &&
      Youtube.watchId(details.documentUrl || details.originUrl) === id;
  }
  function capture(details, document = false) {
    const tabId = details.tabId, id = currentVideoId.get(tabId);
    const generation = generations.get(tabId);
    const filter = browser.webRequest.filterResponseData(details.requestId);
    filters.set(details.requestId, { tabId, filter });
    const chunks = [];
    let size = 0;
    filter.ondata = event => {
      size += event.data.byteLength;
      // ponytail: buffer at most 8 MiB; oversized responses yield no capabilities.
      if (size > 8 * 1024 * 1024) {
        chunks.forEach(chunk => filter.write(chunk));
        filter.write(event.data);
        filter.disconnect();
        filters.delete(details.requestId);
      } else chunks.push(event.data);
    };
    filter.onstop = () => {
      try {
        const decoder = new TextDecoder();
        const text = chunks.map(chunk => decoder.decode(chunk, { stream: true })).join("") + decoder.decode();
        const player = document ? Youtube.initialPlayer(text) : JSON.parse(text);
        if (generation === generations.get(tabId) && id === currentVideoId.get(tabId) && approved(id)) {
          const urls = grants.get(tabId) || new Set();
          Youtube.streams(player, id).forEach(value => urls.add(value));
          grants.set(tabId, urls);
        }
      } catch { /* Unrecognized responses never grant playback. */ }
      chunks.forEach(chunk => filter.write(chunk));
      filter.close();
      filters.delete(details.requestId);
    };
    filter.onerror = () => filters.delete(details.requestId);
  }
  function request(details) {
    if (unrestricted()) {
      if (details.tabId >= 0 && !currentVideoId.has(details.tabId)) reset(details.tabId);
      return {};
    }
    if (!eligible(details)) return { cancel: true };
    const parsed = Youtube.url(details.url);
    if (Youtube.isYoutube(details.url) && parsed?.pathname.startsWith("/youtubei/v1/player")) {
      if (details.method !== "POST" || Youtube.playerId(details.requestBody) !== currentVideoId.get(details.tabId)) return { cancel: true };
      try { capture(details); } catch { return { cancel: true }; }
      return {};
    }
    const stream = Youtube.streamUrl(details.url);
    return { cancel: !stream || !grants.get(details.tabId)?.has(stream) };
  }
  return { currentVideoId, reset, forget, state, configure, request, capture, unrestricted, fresh };
})();
