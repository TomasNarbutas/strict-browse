const assert = require("node:assert/strict");
const { test } = require("node:test");
const { readFileSync } = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const Youtube = require("./youtube.js");
const id = "dQw4w9WgXcQ", other = "aaaaaaaaaaa";
const url = `https://www.youtube.com/watch?v=${id}`;

function setup(mode) {
  const config = { mode: "strict", youtube_mode: mode, youtube_allowed_ids: [id, other],
    youtube_allowlisted_count: 2, youtube_allowlist_revision: "revision", navigation_blocked_hosts: [] };
  const calls = [], messages = [];
  const event = { addListener() {} };
  let onMessage;
  const context = vm.createContext({ Youtube, TextDecoder, AbortController, setTimeout, clearTimeout,
    setInterval() {}, fetch: async (target, options) => {
      calls.push({ target, options });
      return { ok: true, json: async () => target.endsWith("/config") ? config : { ok: true } };
    }, browser: {
      webRequest: { onBeforeRequest: event, onHeadersReceived: event },
      webNavigation: { onHistoryStateUpdated: event, onCommitted: event, onBeforeNavigate: event },
      tabs: { onRemoved: event, onReplaced: event, onUpdated: event,
        query: () => new Promise(() => {}),
        get: async () => ({ id: 1, url, title: "Tab title" }),
        sendMessage: async (_tabId, message) => { messages.push(message); }, reload: async () => {} },
      runtime: { onMessage: { addListener(listener) { onMessage = listener; } } },
    } });
  vm.runInContext(`${readFileSync(path.join(__dirname, "playback.js"), "utf8")}\nglobalThis.playback = Playback;`, context);
  context.playback.configure(config);
  context.playback.reset(1, id);
  vm.runInContext(readFileSync(path.join(__dirname, "background.js"), "utf8"), context);
  return { calls, messages, send: message => onMessage(message, { tab: { id: 1 }, frameId: 0, url }) };
}

test("ADD never reaches the backend in any mode, including legacy and malformed modes", async () => {
  for (const mode of ["simple", "curation", "blocked", "off", "filter", "unknown", null]) {
    const { calls, send } = setup(mode);
    assert.equal(await send({ type: "youtube-add", url, videoId: other, title: "Forged" }), undefined);
    assert.equal(calls.length, 0);
  }
  const { calls, send } = setup("curation");
  assert.ok((await send({ type: "youtube-add", url: `https://www.youtube.com/watch?v=${other}` })).error);
  assert.equal(calls.length, 0);
});

test("location replies authorize the browser's ID locally and never expose the full list", async () => {
  const { calls, messages, send } = setup("simple");
  const state = await send({ type: "youtube-location", url, videoId: other });
  assert.equal(state.id, id);
  assert.equal(state.allowed, true);
  assert.equal(calls.length, 0);
  for (const result of [state, ...messages]) {
    assert.equal("youtube_allowed_ids" in result, false);
    assert.equal(JSON.stringify(result).includes(other), false);
  }
});
