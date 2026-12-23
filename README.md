# Strict Browse v2

Login gate + system-wide DNS/firewall enforcement for Pop!_OS.

## Architecture

- **Gate** (`bin/strict-browse-gate`) — GTK4 UI at login; talks to enforcer via Unix socket (no sudo).
- **Enforcer** (`bin/strict-browse-enforcer`) — root daemon; owns config, dnsmasq, nftables, session state.
- **Firefox enterprise policies** — `WebsiteFilter` blocking with `DNSOverHTTPS` disabled; the add-on is retired.
- **Loopback HTTP API** (`127.0.0.1:17543`, full install only) — retained for terminal `yts`/`whitelist`; independent of the retired add-on.

## Install

This installer targets **Pop!_OS** with systemd, systemd-resolved, and a
native Firefox installation. It runs a root service and manages system-wide
DNS, a dedicated nftables table, and Firefox enterprise policies. It masks
the system `dnsmasq.service` while its own DNS service is in use. Try the
install and uninstall on a disposable VM first.

Run from the repository as your normal desktop user:

```bash
sudo ./install.sh --laptop   # Free, Simple Block, and Lockdown
```

Use `sudo ./install.sh` for the full profile, which also includes custom
Strict mode and the YouTube whitelist workflow. The laptop profile does
not start the YouTube loopback service. Free keeps the permanent Pornhub
and TikTok blocks in both profiles.

Log out and back in.

Firefox blocking is policy-only. Installation does not build or install an XPI.
Strict Browse manages `WebsiteFilter` and `DNSOverHTTPS` while installed
and tells Firefox to remove the retired Strict Browse add-on. It preserves
other add-ons' settings and unrelated enterprise policies. The
[retired add-on source](firefox-extension/README.md) remains in the repository.
Repository edits do not alter the installed service or Firefox.

## Usage

- The laptop gate offers **Free**, **Simple Block**, and **Lockdown**.
  Simple Block uses the built-in block list without opening the site editor.
  The full profile also offers custom **Strict** mode and **YouTube whitelist**.
- A single screen shows only the fullscreen gate; on a multi-monitor setup,
  the other screens show plain white.
- One choice per login session.
- Strict mode persists across reboot until you choose **Free** at the gate.
- If Firefox is already open when you change modes, fully quit and reopen it
  so it loads the new policy. In Free, YouTube should work. If it does not,
  run `strict-browse status` to check the switch completed, then check
  `about:policies` for the active `WebsiteFilter`.

### Relaxation gate

The enforcer, not GTK, owns a 60-second monotonic deadline starting when it
issues a gate token. Tightening and identical Strict configurations apply
immediately. Removing blocks, adding whitelist allowances, disabling protection,
switching toward a less restrictive list, and Free return
`{"ok": false, "error": "retry_after:N"}` until the deadline. GTK retries and
displays that server-provided remaining time; cancelling leaves enforcement intact.
Successful mode changes consume the token and its root-only `token_created_at`
sidecar. Lockdown and lockdown-scoped tokens cannot relax modes.

Simple and YouTube-filter presets may reopen without clearing the login marker;
the legacy Simple preset containing `youtube.com.all` also remains reopenable.
Custom Strict and Free retain once-per-login behavior. `strict-browse free`
uses the same enforcer gate and waits, with no direct-apply fallback; Ctrl-C
cancels the wait. No installed service or live configuration is changed by
editing this repository.

### Enforcement baseline

- Strict blacklists always include the non-YouTube `SIMPLE_BLOCK_DOMAINS`
  baseline and its domain companions; custom entries add to it.
- Strict whitelists cannot override that baseline. Parent exceptions that would
  reopen a blocked child (for example `google.com` reopening `mail.google.com`)
  are omitted too; allow specific safe subdomains instead.
- Pornhub and TikTok, including configured companions, remain blocked in every
  mode, including Free. Cursor's built-in access remains available.
- YouTube is allowed in Free mode. Simple Block's `youtube.com` rule blocks
  YouTube navigation, but not its CDNs. The explicit `youtube.com.all` rule
  blocks the full YouTube domain expansion. There is no Firefox add-on
  playback gate. Full-profile YouTube curation blocks browser navigation
  and keeps the terminal approval tools available.
- Generated DNS rules use only Cloudflare Families `1.1.1.3` and `1.0.0.3`.
  dnsmasq uses `no-resolv`; systemd-resolved's override clears `FallbackDNS`.
  There is no unfiltered `1.1.1.1` fallback while enforcement is enabled.

Proxy/PAC enforcement is deferred. This is a practical self-control boundary:
ordinary browser denial relies on DNS, managed Firefox, and the absence of other
browsers on the target machine. Deliberate bypasses such as `curl -x` through a
remote proxy are out of scope; this is not an adversarial network sandbox.

## Commands

```bash
strict-browse status          # current mode (no root)
sudo strict-browse free         # enforcer-gated switch to Free (60s wait)
sudo strict-browse apply        # re-apply rules from config
/opt/strict-browse/bin/strict-browse-gate   # open gate manually (once per session)
```

## Uninstall

Choose **Free** at the gate first, then:

```bash
sudo ./uninstall.sh
```

Check that DNS works after uninstall and restart Firefox to reload its policies.
On an older install without saved settings, the uninstaller may not be able to
recover the exact pre-install DNS or Firefox configuration.

### Laptop smoke test

On a clean Pop!_OS VM, install with `--laptop`, then run
`./tests/verify_install.sh` as your desktop user. Log in with one display
enabled and confirm there is one fullscreen gate with three readable buttons:
Free, Simple Block, and Lockdown. Choose Simple Block and confirm Firefox
blocks YouTube after restarting. Log in again, choose Free, wait for the
switch, and reopen Firefox to confirm YouTube plays. Try a short Lockdown
and verify it rejects switching to Free until it expires. Return to Free,
uninstall, and confirm DNS and Firefox still work after reboot.

## Development

```bash
PYTHONPATH=. /usr/bin/python3 -m unittest discover -s tests -v  # system GTK bindings
node --test firefox-extension/*.test.cjs                       # retired add-on
bash tests/test_terminal.sh                                    # full-profile tools
./tests/verify_install.sh                                      # after install
```
