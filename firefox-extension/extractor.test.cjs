const assert = require("node:assert/strict");
const { test } = require("node:test");
const Youtube = require("./youtube.js");
const id = "dQw4w9WgXcQ";

test("extracts exact IDs from watch, shorts, embed and live URLs", () => {
  for (const path of [`watch?v=${id}`, `watch?list=x&v=${id}&t=12`, `shorts/${id}`, `embed/${id}?autoplay=1`, `live/${id}`]) {
    assert.equal(Youtube.videoId(`https://www.youtube.com/${path}`), id);
  }
  assert.equal(Youtube.videoId(`https://www.youtube-nocookie.com/embed/${id}`), id);
  assert.equal(Youtube.videoId(`https://m.youtube.com/watch?v=${id}`), id);
});

test("rejects feed, partial IDs, duplicate v, confusing keys and foreign hosts", () => {
  for (const path of ["shorts", "shorts/", `shorts/${id}X`, `embed/${id}/extra`, "watch?v=short", `watch?v=${id}&v=${id}`, `watch?preview_v=${id}`, `watch?v=${id}X`]) {
    assert.equal(Youtube.videoId(`https://www.youtube.com/${path}`), null, path);
  }
  for (const value of [`https://youtube.com.evil.test/watch?v=${id}`, `https://evil.test/watch?v=${id}`, `ftp://youtube.com/watch?v=${id}`, "not a URL"]) {
    assert.equal(Youtube.videoId(value), null);
  }
  assert.equal(Youtube.watchId(`https://youtube.com/embed/${id}`), null);
  assert.equal(Youtube.watchId(`https://youtube-nocookie.com/watch?v=${id}`), null);
});

test("only exact verified streaming URLs become candidates", () => {
  const url = "https://r1.googlevideo.com/videoplayback?opaque=abc";
  assert.deepEqual(Youtube.streams({ videoDetails: { videoId: id }, streamingData: { formats: [{ url }, { signatureCipher: "cipher" }, { url: "https://evil.test/video" }] } }, id), [url]);
  assert.deepEqual(Youtube.streams({ videoDetails: { videoId: "aaaaaaaaaaa" }, streamingData: { formats: [{ url }] } }, id), []);
  assert.equal(Youtube.streamUrl("https://googlevideo.com.evil.test/video"), null);
  assert.equal(Youtube.streamUrl("https://user@googlevideo.com/video"), null);
});

test("parses player request bytes and balanced initial player JSON", () => {
  const bytes = new TextEncoder().encode(JSON.stringify({ videoId: id }));
  assert.equal(Youtube.playerId({ raw: [{ bytes: bytes.slice(0, 9) }, { bytes: bytes.slice(9) }] }), id);
  assert.equal(Youtube.playerId({ raw: [{ file: "not bytes" }] }), null);
  assert.equal(Youtube.playerId(undefined), null);
  const player = { videoDetails: { videoId: id, title: 'Braces } and "quotes"' } };
  assert.deepEqual(Youtube.initialPlayer(`<script>var ytInitialPlayerResponse = ${JSON.stringify(player)};</script>`), player);
  assert.equal(Youtube.initialPlayer("ytInitialPlayerResponse = {invalid}"), null);
  assert.equal(Youtube.initialPlayer("no player"), null);
});
