# Retired Firefox companion

The add-on is retired in favor of enterprise-policy-only Firefox blocking:
`WebsiteFilter` (curation Block-all; Simple Block's non-YouTube baseline) and
`DNSOverHTTPS` disabled. `install.sh` no longer copies these sources or builds an
XPI. Policy regeneration removes all `ExtensionSettings`, including stale entries;
other administrator keys retain their existing preservation behavior.
`/var/lib/strict-browse/extension_xpi_url` is no longer consulted and is left untouched.

The loopback HTTP API at `127.0.0.1:17543` remains active for terminal `yts` and
`whitelist`. Source and `build.py` are retained for reference and tests only, not
deployment. Repository edits do not modify live policies or Firefox profiles.
The sections below describe the **archived add-on**, not current enforcement;
its playback gating is no longer part of deployment.

## Status and integration prerequisites

This directory implements the companion, **not a completed deployment**.
The service owns approval storage and authorization. Add videos through terminal
`yts`, which uses POST `/youtube/allow`; the extension never adds videos, never
POSTs, and never renders an ADD button. Service-side write authorization is
required independently of the extension.

The companion expects `GET http://127.0.0.1:17543/config` to return the existing
fields plus:

```json
{
  "mode": "strict",
  "navigation_blocked_hosts": [],
  "youtube_mode": "curation",
  "youtube_allowed_ids": ["dQw4w9WgXcQ"],
  "youtube_allowlisted_count": 1,
  "youtube_allowlist_revision": "revision"
}
```

- Valid `youtube_mode` values are `off`, `simple`, `curation`, and `blocked`.
  Legacy `filter`, unknown values, and malformed config fail closed.
- `curation` denies all YouTube media, including allowlisted IDs. Browsing is
  blocked by managed policy Block-all; the extension is the media backstop,
  not the owner of that browsing policy. Adds remain terminal-only.
- `simple` permits only allowlisted watch-page playback with verified streams;
  `blocked` denies all media. Neither offers ADD.
- Explicit fresh `youtube_mode: off` disables playback gating (with a valid
  `mode` of `free` or `strict`).
- `youtube_allowed_ids`: array of exact 11-character video IDs, authoritative
  on every poll. No cached storage fallback can authorize playback.
- All config calls time out after three seconds; polling runs every 15 seconds.
  Failure or invalid schema revokes grants. A 20-second freshness lease bounds
  stale authorization even while a poll is pending. Changed configuration
  clears grants and reloads tracked tabs, discarding buffered playback. Thus
  removal is observed at the next poll, not instantaneously at the server.
- The extension cannot undo DNS or enterprise blocks. Deploy the matching
  service contract and managed Block-all policy before relying on curation.

Proxy/PAC enforcement is deferred as a practical self-control limit. Ordinary
browser denial relies on DNS, managed Firefox, and the absence of other browsers
on the target machine. Deliberate `curl -x` remote-proxy bypasses are out of scope;
this is not an adversarial network sandbox.

## Enforcement

MV2 uses Firefox's blocking webRequest API and a `Map<tabId,currentVideoId>`.
Top-level navigation resets document generations; SPA history changes to a new
video force a full watch-page navigation. Content messages are checked against
the actual sender tab URL, never trusted as ID or CDN authorization.

Player POST requests require a top-level approved watch page and matching
request-body videoId. The background inspects the returned player JSON (or the
initial watch document's `ytInitialPlayerResponse`) and checks
`videoDetails.videoId` before recording **exact** stream URLs. A googlevideo URL
has no dependable YouTube videoId; an approved tab alone therefore never grants
CDN access. Grants cannot cross tabs, frames, navigations, or extension restarts.

Unknown requests, other player IDs, previews, prefetch of other videos, embeds,
and unverified stream URLs are denied. Valid `/shorts/ID`, `/embed/ID`, and
`/live/ID` top-level URLs become `/watch?v=ID`; invalid/feed routes are blocked.
Search, ordinary HTML, thumbnails, and non-player APIs are not media rules.
The existing Discord content script remains separate and unchanged.

**Conservative compatibility limits:** cipher-only formats, DASH/HLS manifest
chains, modified query strings (including range/rn/rbuf), and unrecognized HTML
player serialization receive no grants. This intentionally favors denial over
guessing stream identity, but means some approved videos will not play. Do not
fix compatibility by allowing an entire CDN, tab, or query-stripped URL. A next
implementation would need verified mappings for those formats with negative
tests before enabling them.

The response headers request `no-store`; revocation/reinitialization reloads
tracked tabs with `bypassCache` to discard their buffered media. These measures
are not proof against every pre-existing service-worker cache/BFCache behavior
or Firefox event-ordering race. Test a signed build on the target Firefox;
restart Firefox when deploying to avoid grandfathering already-running media.
No claim of complete cached-playback isolation is made without that test.

The content script is UX only: an accessible status placeholder and best-effort
pause, with approvals directed to terminal `yts`. Removing those elements or
the entire content script never creates a background stream grant.

## Archived signing workflow (not used by deployment)

1. From the repository root, build the **unsigned AMO submission input**:

   ```sh
python3 firefox-extension/build.py /tmp/strict-browse-1.1.3-unsigned.xpi
python3 -m zipfile --list /tmp/strict-browse-1.1.3-unsigned.xpi
   ```

   The Python stdlib builder packages only `manifest.json`, `background.js`,
   `content.js`, `content.css`, `youtube.js`, `playback.js`, and
   `youtube-content.js` at the archive root, with fixed order, timestamps and
   permissions. Tests/docs are excluded; no additional dependencies are needed.
    This local artifact is **unsigned**; the builder is dormant in deployment.
2. Submit privately through AMO's **unlisted/self-distributed** signing channel.
   Obtain the signed XPI for `strict-browse@local`; review current AMO data
   collection declarations before submission. Each updated version needs signing.

The former URL-file/force-install deployment workflow has been removed. No signed
add-on is required for the current policy-only deployment.

References:
- [Firefox response filters](https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/API/webRequest/filterResponseData)
- [SPA history event](https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/API/webNavigation/onHistoryStateUpdated)
- [Signing and distribution](https://extensionworkshop.com/documentation/publish/signing-and-distribution-overview/)
- [ExtensionSettings](https://mozilla.github.io/policy-templates/#extensionsettings)

## Automated checks

```sh
node --test firefox-extension/*.test.cjs
python3 -m unittest discover -s tests -p test_extension_xpi.py
```

These cover extraction, mocked background policy, and reproducible XPI contents,
not Firefox network/cache behavior. Packaging uses only Python's standard library.

## Manual release QA matrix — not executed here

Use an isolated managed test installation, the signed XPI, and a fixture service
implementing the above contract. Never alter a daily-use profile for this test.
Inspect actual Network requests/media playback, not just hidden elements.

| Scenario | Expected |
| --- | --- |
| `simple`: home/search/results/thumbnails | Load normally; no preview/autoplay bytes authorized |
| `simple`: unapproved watch, keyboard play, hover previews | Playback denied; no ADD; blocked status visible |
| Terminal approval then `simple` | Poll refreshes approval; supported verified stream plays; no extension POST |
| `curation`: home/search/watch, approved or not | Policy Block-all denies browsing; extension denies all media; no ADD |
| `blocked`: approved/unapproved watch | No ADD; zero playback, including previously approved IDs |
| `simple` → `curation` while open | Buffered media destroyed at poll; no retained playback grants |
| `/shorts`, `/shorts/`, invalid ID | Feed blocked (SPA returns to home) |
| `/shorts/ID`, `/live/ID`, top-level `/embed/ID` | Full watch navigation; approval still required |
| Embedded YouTube/nocookie on another site | Frame and media blocked in gated modes, even for an approved ID |
| Approved A → unapproved B via SPA/back/forward | Old grants cleared; old buffered A destroyed; B denied |
| Approved A → approved B; late A player response | B needs its own verified streams; late A grants rejected |
| Playlist/prefetch/autoplay B while A plays | B player body denied even if B separately approved |
| Two tabs, duplicate tab, copied signed CDN URL | No cross-tab grants; identical IDs still need independent verification |
| Direct CDN, unknown tab, worker-origin request | Denied without exact current-document provenance |
| Remove approval while playing, including buffered/offline media | Poll reloads open tracked tabs; playback stops; no fresh stream granted |
| Service 500/refused/hung/malformed config | Media fails closed; tabs reload once on revocation, not every second |
| Warm disk/memory cache, service worker, BFCache, restart | No unauthorized replay; any bypass blocks release |
| No content script/removed placeholder | Network enforcement unchanged |
| Cipher-only/manifest/range-mutated format | Denied; record compatibility failure, never broaden CDN access |
| Free + off with healthy service | Normal playback; subsequent service outage fails closed |
| Discord and non-YouTube blocked domains | Existing restriction behavior retained |
| Light/dark theme at 375/768/1280 px, 200% zoom | Status readable and unclipped; no ADD in any mode |

These archived add-on release checks are not prerequisites for policy-only deployment.
