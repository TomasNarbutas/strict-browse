/* UX only. Removing this entire script does not grant a network capability. */
(() => {
  let state = { allowed: false, available: false };
  let lastUrl = "";
  let scheduled = false;
  const placeholder = document.createElement("p");
  placeholder.id = "strict-browse-playback-status";
  placeholder.setAttribute("role", "status");
  placeholder.setAttribute("aria-live", "polite");

  function render() {
    const id = Youtube.watchId(location.href);
    const title = document.querySelector("ytd-watch-metadata h1, #info-contents h1, h1.title");
    const text = !state.available ? "Playback blocked: local approval service unavailable." :
      "Playback blocked. Manage approvals in terminal yts; playback requires simple mode and an approved watch page.";
    if (placeholder.textContent !== text) placeholder.textContent = text;
    if (!state.allowed && id && title) {
      if (placeholder.parentElement !== title.parentElement) title.after(placeholder);
    } else placeholder.remove();
    // Best-effort immediate UX; browser document reload is the buffered-playback boundary.
    if (!state.allowed) document.querySelectorAll("video, audio").forEach(media => {
      media.autoplay = false;
      media.pause();
    });
  }

  async function initialize() {
    const url = location.href;
    if (url !== lastUrl) { lastUrl = url; state = { allowed: false, available: false }; }
    try {
      const next = await browser.runtime.sendMessage({ type: "youtube-location", url });
      if (location.href === url && next && !next.error) state = next;
    } catch { state = { allowed: false, available: false }; }
    render();
  }

  browser.runtime.onMessage.addListener(message => {
    if (message?.type === "youtube-state") { state = message; render(); }
  });
  document.addEventListener("play", event => { if (!state.allowed && event.target.pause) event.target.pause(); }, true);
  document.addEventListener("yt-navigate-finish", initialize);
  const observer = new MutationObserver(() => {
    if (scheduled) return;
    scheduled = true;
    queueMicrotask(() => {
      scheduled = false;
      if (location.href !== lastUrl) initialize();
      else render();
    });
  });
  function start() {
    observer.observe(document.documentElement, { childList: true, subtree: true });
    initialize();
  }
  if (document.documentElement) start();
  else document.addEventListener("DOMContentLoaded", start, { once: true });
})();
