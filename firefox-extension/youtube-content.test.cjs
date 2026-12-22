const assert = require("node:assert/strict");
const { test } = require("node:test");
const { readFileSync } = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const Youtube = require("./youtube.js");

test("content never creates ADD or sends approvals, even with legacy filterMode state", async () => {
  for (const mode of ["off", "simple", "curation", "blocked", "filter", "unknown"]) {
    const created = [], sent = [];
    let receive, mutate;
    const title = { parentElement: {}, after(node) { node.parentElement = this.parentElement; } };
    const state = { available: true, allowed: mode === "off" || mode === "simple", filterMode: true };
    const context = vm.createContext({ Youtube,
      location: { href: "https://www.youtube.com/watch?v=dQw4w9WgXcQ" }, queueMicrotask,
      document: {
        documentElement: {}, addEventListener() {},
        createElement(tag) {
          created.push(tag);
          return { setAttribute() {}, remove() { this.parentElement = null; } };
        },
        querySelector: () => title, querySelectorAll: () => [],
      },
      MutationObserver: class { constructor(callback) { mutate = callback; } observe() {} },
      browser: { runtime: {
        sendMessage: async message => { sent.push(message); return state; },
        onMessage: { addListener(callback) { receive = callback; } },
      } },
    });
    vm.runInContext(readFileSync(path.join(__dirname, "youtube-content.js"), "utf8"), context);
    await Promise.resolve();
    receive({ type: "youtube-state", ...state });
    mutate();
    await Promise.resolve();
    assert.deepEqual(created, ["p"]);
    assert.deepEqual(sent.map(message => message.type), ["youtube-location"]);
  }
});
