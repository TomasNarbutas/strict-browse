# Strict Browse for Pop!_OS

A login gate that lets you choose **Free browsing mode** or **Strict working mode** with a whitelist or blacklist. Strict rules are enforced system-wide via DNS and firewall rules.

## How it works

1. On login, a fullscreen picker appears.
2. **Free browsing mode** removes all restrictions.
3. **Strict working mode** lets you configure a whitelist or blacklist, then blocks everything else (or only listed sites) at the DNS layer. Reusable **folders** (e.g. "Social media") can be created, edited, and dragged into either column.
4. Restrictions persist across reboots until you explicitly choose **Free** at the gate.
5. There is no in-session pause or disable — log out or reboot to open the gate again.
6. **Cursor always stays reachable** — built-in domains (`cursor.com`, `cursor.sh`, `cursorapi.com`, etc.) are automatically allowed in both whitelist and blacklist modes.
7. **One gate per login session** — after you choose Free or Strict, the gate cannot be reopened until you log out or reboot. Manual commands like `python3 /opt/strict-browse/gate/main.py` are blocked.

## Install

```bash
cd ~/Projects/strict-browse
chmod +x install.sh uninstall.sh enforcer/*.sh
sudo ./install.sh
```

Log out and back in (or reboot) to test.

## Uninstall

```bash
sudo ./uninstall.sh
```

## Files

| Path | Purpose |
|------|---------|
| `/opt/strict-browse/` | Application |
| `/var/lib/strict-browse/config.json` | Persistent mode + domain list |
| `/run/strict-browse/session.json` | Active session copy for enforcer |
| `~/.config/autostart/strict-browse-gate.desktop` | Login gate |

## Limitations

- During a strict session, mode and site lists can only be changed once per login at the gate. Config is locked, gate files are unreadable, and `gate-open` / `gate-apply` refuse repeat use in the same session.
- `sudo` or recovery mode can still bypass restrictions.
- VPNs, Tor, or hardcoded IPs may bypass DNS filtering.
- Whitelist mode may need extra CDN domains for complex sites (e.g. YouTube).
- Firefox companion extension auto-closes blocked tabs; other browsers show immediate connection errors.

## Development

Run unit tests:

```bash
python3 -m unittest discover -s tests -v
```

After installing, verify the system setup:

```bash
./tests/verify_install.sh
```
