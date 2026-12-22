/* Shared pure helpers: no page-provided IDs or CDN hints are trusted. */
const Youtube = (() => {
  const ID = /^[A-Za-z0-9_-]{11}$/;
  const PATH = /^\/(watch\?.*v=|shorts\/|embed\/|live\/)([A-Za-z0-9_-]{11})(?=$|[?&#])/;
  const hostMatches = (host, domain) => host === domain || host.endsWith(`.${domain}`);
  function url(value) {
    try { return new URL(value); } catch { return null; }
  }
  function isYoutube(value) {
    const parsed = url(value);
    return !!parsed && ["http:", "https:"].includes(parsed.protocol) &&
      ["youtube.com", "youtube-nocookie.com"].some(domain => hostMatches(parsed.hostname, domain));
  }
  function videoId(value) {
    const parsed = url(value);
    if (!isYoutube(value)) return null;
    const match = `${parsed.pathname}${parsed.search}`.match(PATH);
    if (!match) return null;
    if (parsed.pathname === "/watch") {
      const ids = parsed.searchParams.getAll("v");
      return ids.length === 1 && ID.test(ids[0]) ? ids[0] : null;
    }
    return match[2];
  }
  function watchId(value) {
    const parsed = url(value);
    return parsed && hostMatches(parsed.hostname, "youtube.com") && parsed.pathname === "/watch"
      ? videoId(value) : null;
  }
  function streamUrl(value) {
    const parsed = url(value);
    return parsed?.protocol === "https:" && !parsed.username && !parsed.password &&
      (hostMatches(parsed.hostname, "googlevideo.com") ||
       (hostMatches(parsed.hostname, "youtube.com") && parsed.pathname === "/videoplayback"))
      ? parsed.href : null;
  }
  function playerId(body) {
    try {
      const decoder = new TextDecoder();
      const text = (body?.raw || []).map(part => decoder.decode(part.bytes, { stream: true })).join("") + decoder.decode();
      const id = JSON.parse(text).videoId;
      return ID.test(id || "") ? id : null;
    } catch { return null; }
  }
  function initialPlayer(html) {
    const marker = /(?:var\s+)?ytInitialPlayerResponse\s*=\s*(\{)/g.exec(html);
    if (!marker) return null;
    const start = marker.index + marker[0].length - 1;
    let depth = 0, quoted = false, escaped = false;
    for (let i = start; i < html.length; i++) {
      const ch = html[i];
      if (quoted) {
        if (escaped) escaped = false;
        else if (ch === "\\") escaped = true;
        else if (ch === '"') quoted = false;
      } else if (ch === '"') quoted = true;
      else if (ch === "{") depth++;
      else if (ch === "}" && --depth === 0) {
        try { return JSON.parse(html.slice(start, i + 1)); } catch { return null; }
      }
    }
    return null;
  }
  function streams(player, id) {
    if (!id || player?.videoDetails?.videoId !== id) return [];
    const data = player.streamingData;
    return [...(data?.formats || []), ...(data?.adaptiveFormats || [])]
      .map(format => streamUrl(format.url)).filter(Boolean);
  }
  return { ID, url, isYoutube, videoId, watchId, streamUrl, playerId, initialPlayer, streams };
})();
if (typeof module !== "undefined") module.exports = Youtube;
