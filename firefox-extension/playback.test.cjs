const assert = require("node:assert/strict");
const { test } = require("node:test");
const { readFileSync } = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const Youtube = require("./youtube.js");
const id = "dQw4w9WgXcQ", other = "aaaaaaaaaaa";
const url = "https://r1.googlevideo.com/videoplayback?opaque=abc";
const watch = `https://www.youtube.com/watch?v=${id}`;
const config = { mode: "strict", youtube_mode: "simple", youtube_allowed_ids: [id, other] };

function setup() {
  const filters = new Map();
  let now = 100;
  const context = vm.createContext({ Youtube, TextDecoder, Date: { now: () => now }, browser: {
    webRequest: { filterResponseData(requestId) {
      const filter = { closed: false, output: [], write(chunk) { this.output.push(chunk); }, close() { this.closed = true; }, disconnect() {} };
      filters.set(requestId, filter);
      return filter;
    } },
  } });
  vm.runInContext(`${readFileSync(path.join(__dirname, "playback.js"), "utf8")}\nglobalThis.playback = Playback;`, context);
  return { gate: context.playback, filters, advance: ms => { now += ms; } };
}
const request = (overrides = {}) => ({ tabId: 1, frameId: 0, url, documentUrl: watch, type: "media", method: "GET", requestId: "media", ...overrides });
function grant(gate, filters, tabId = 1, videoId = id) {
  const body = new TextEncoder().encode(JSON.stringify({ videoId }));
  const details = request({ tabId, requestId: "player", method: "POST", type: "xmlhttprequest", url: "https://www.youtube.com/youtubei/v1/player", requestBody: { raw: [{ bytes: body }] } });
  assert.equal(gate.request(details).cancel, undefined);
  const filter = filters.get("player");
  filter.ondata({ data: new TextEncoder().encode(JSON.stringify({ videoDetails: { videoId }, streamingData: { formats: [{ url }] } })).buffer });
  filter.onstop();
}

test("unknown startup, invalid config and approved tabs without URL provenance deny media", () => {
  const { gate } = setup();
  assert.equal(gate.request(request()).cancel, true);
  gate.configure(config);
  gate.reset(1, id);
  assert.equal(gate.request(request()).cancel, true);
  gate.configure({ mode: "free" });
  assert.equal(gate.request(request()).cancel, true);
  assert.equal(gate.state(1).available, false);
});

test("binds exact URLs to current ID, document and tab; denies previews and embeds", () => {
  const { gate, filters } = setup();
  gate.configure(config);
  gate.reset(1, id);
  grant(gate, filters);
  assert.equal(gate.request(request()).cancel, false);
  for (const overrides of [{ tabId: -1 }, { tabId: 2 }, { frameId: 1 }, { url: `${url}&range=0-100` }, { documentUrl: "https://www.youtube.com/results?search_query=music" }, { documentUrl: undefined, originUrl: undefined }, { documentUrl: `https://www.youtube.com/watch?v=${other}` }]) {
    assert.equal(gate.request(request(overrides)).cancel, true);
  }
  gate.reset(2, id);
  assert.equal(gate.request(request({ tabId: 2 })).cancel, true);
  gate.reset(1, other);
  assert.equal(gate.request(request({ documentUrl: `https://www.youtube.com/watch?v=${other}` })).cancel, true);
});

test("prefetch player ID mismatch and missing request body fail closed", () => {
  const { gate } = setup();
  gate.configure(config);
  gate.reset(1, id);
  for (const requestBody of [undefined, { raw: [{ bytes: new TextEncoder().encode(JSON.stringify({ videoId: other })) }] }]) {
    assert.equal(gate.request(request({ url: "https://www.youtube.com/youtubei/v1/player", method: "POST", requestBody })).cancel, true);
  }
});

test("navigation invalidates delayed responses even when the same ID returns", () => {
  const { gate, filters } = setup();
  gate.configure(config);
  gate.reset(1, id);
  gate.capture(request({ requestId: "late" }));
  const filter = filters.get("late");
  gate.reset(1, other);
  gate.reset(1, id);
  assert.equal(filter.closed, true);
  filter.ondata({ data: new TextEncoder().encode(JSON.stringify({ videoDetails: { videoId: id }, streamingData: { formats: [{ url }] } })).buffer });
  filter.onstop();
  assert.equal(gate.request(request()).cancel, true);
});

test("revocation, expiry, failure and tab removal invalidate existing grants", () => {
  for (const action of [gate => gate.configure({ ...config, youtube_allowed_ids: [] }), gate => gate.configure(null), gate => gate.forget(1)]) {
    const { gate, filters } = setup();
    gate.configure(config);
    gate.reset(1, id);
    grant(gate, filters);
    action(gate);
    assert.equal(gate.request(request()).cancel, true);
  }
  const { gate, filters, advance } = setup();
  gate.configure(config);
  gate.reset(1, id);
  grant(gate, filters);
  advance(20001);
  assert.equal(gate.request(request()).cancel, true);
  assert.equal(gate.configure(null).length, 1);
  assert.equal(gate.configure(null).length, 0, "outage must not cause an endless reload loop");
});

test("free bypass requires explicit fresh off config", () => {
  const { gate, advance } = setup();
  gate.configure({ ...config, mode: "free", youtube_mode: "curation" });
  assert.equal(gate.request(request()).cancel, true);
  gate.configure({ ...config, mode: "free", youtube_mode: "off" });
  assert.equal(gate.request(request()).cancel, undefined);
  advance(20001);
  assert.equal(gate.request(request()).cancel, true);
});

test("backend modes expose playback state without ADD or the allowlist", () => {
  for (const mode of ["off", "simple", "curation", "blocked"]) {
    for (const videoId of [id, "bbbbbbbbbbb"]) {
      const { gate } = setup();
      gate.configure({ ...config, youtube_mode: mode });
      gate.reset(1, videoId);
      const state = gate.state(1);
      assert.equal(state.available, true);
      assert.equal(state.allowed, mode === "off" || (mode === "simple" && videoId === id));
      assert.deepEqual(Object.keys(state).sort(), ["allowed", "available", "id"]);
      if (mode !== "simple") assert.equal(gate.request(request()).cancel, mode === "off" ? undefined : true);
    }
  }
});

test("curation and blocked revoke simple playback even when the ID remains allowlisted", () => {
  for (const mode of ["curation", "blocked"]) {
    const { gate, filters } = setup();
    gate.configure(config);
    gate.reset(1, id);
    grant(gate, filters);
    assert.equal(gate.configure({ ...config, youtube_mode: mode }).length, 1);
    gate.reset(1, id);
    assert.equal(gate.request(request()).cancel, true);
    assert.equal(gate.request(request({ url: "https://www.youtube.com/youtubei/v1/player", method: "POST" })).cancel, true);
  }
});

test("curation denies every media endpoint, context and allowlist state", () => {
  for (const videoId of [id, "bbbbbbbbbbb", null]) {
    const { gate } = setup();
    gate.configure({ ...config, youtube_mode: "curation" });
    gate.reset(1, videoId);
    for (const target of [url, "https://www.youtube.com/videoplayback", "https://www.youtube.com/youtubei/v1/player",
      "https://www.youtube-nocookie.com/videoplayback", "https://www.youtube-nocookie.com/youtubei/v1/player",
      "https://youtubei.googleapis.com/youtubei/v1/player"]) {
      for (const context of [{}, { frameId: 1 }, { tabId: -1 }, { documentUrl: "https://www.youtube.com/" }]) {
        assert.equal(gate.request(request({ ...context, url: target, method: "POST",
          requestBody: { raw: [{ bytes: new TextEncoder().encode(JSON.stringify({ videoId: id })) }] } })).cancel, true);
      }
    }
  }
});

test("malformed config fails closed and off expires at exactly twenty seconds", () => {
  for (const invalid of [null, ...["filter", "unknown", null, undefined, 1, {}, []].map(youtube_mode => ({ ...config, youtube_mode })), { ...config, mode: "unknown" },
    { ...config, youtube_allowed_ids: undefined }, { ...config, youtube_allowed_ids: [123] },
    { ...config, youtube_allowed_ids: ["bad"] }]) {
    const { gate } = setup();
    gate.configure({ ...config, youtube_mode: "off" });
    gate.configure(invalid);
    gate.reset(1, id);
    assert.equal(gate.state(1).available, false);
    assert.equal(gate.state(1).allowed, false);
    assert.equal(gate.request(request()).cancel, true);
  }
  const { gate, advance } = setup();
  gate.configure({ ...config, youtube_mode: "off" });
  advance(19999);
  assert.equal(gate.request(request()).cancel, undefined);
  advance(1);
  assert.equal(gate.request(request()).cancel, true);
});
