#!/usr/bin/env python3
"""Write Firefox enterprise policy for the strict-browse companion extension."""

from __future__ import annotations

import json
import sys
from pathlib import Path


def main() -> int:
    xpi = Path(sys.argv[1]).resolve()
    policy_path = Path(sys.argv[2])
    policies: dict = {}
    if policy_path.is_file():
        policies = json.loads(policy_path.read_text())
    ext_settings = policies.setdefault("policies", {}).setdefault("ExtensionSettings", {})
    if "*" not in ext_settings:
        ext_settings["*"] = {"installation_mode": "allowed"}
    install = policies.setdefault("policies", {}).setdefault("Extensions", {}).setdefault("Install", [])
    entry = f"file://{xpi}"
    if entry not in install:
        install.append(entry)
    policies.setdefault("policies", {})["DNSOverHTTPS"] = {"Enabled": False}
    policy_path.write_text(json.dumps(policies, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
