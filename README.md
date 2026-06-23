# Strict Browse v2

Login gate + system-wide DNS/firewall enforcement for Pop!_OS.

## Architecture

- **Gate** (`bin/strict-browse-gate`) — GTK4 UI at login; talks to enforcer via Unix socket (no sudo).
- **Enforcer** (`bin/strict-browse-enforcer`) — root daemon; owns config, dnsmasq, nftables, session state.
- **Firefox extension** — reads `http://127.0.0.1:17543/config` and closes blocked tabs.

## Install

```bash
cd ~/strict-browse
chmod +x install.sh uninstall.sh bin/*
sudo ./install.sh
```

Log out and back in.

## Usage

- Every login: choose **Free** or **Strict** on your **primary monitor**; other monitors show plain white.
- One choice per login session.
- Strict mode persists across reboot until you choose **Free** at the gate.

## Commands

```bash
strict-browse status          # current mode (no root)
sudo strict-browse free         # emergency switch to free mode
sudo strict-browse apply        # re-apply rules from config
/opt/strict-browse/bin/strict-browse-gate   # open gate manually (once per session)
```

## Uninstall

Choose **Free** at the gate first, then:

```bash
sudo ./uninstall.sh
```

## Development

```bash
PYTHONPATH=. python3 -m unittest discover -s tests -v
./tests/verify_install.sh     # after install
```
