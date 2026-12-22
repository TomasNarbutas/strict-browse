#!/usr/bin/env python3
"""Write Firefox enterprise policies for strict-browse enforcement."""

from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
from copy import deepcopy
from pathlib import Path
from urllib.parse import quote

from strict_browse.common.allowlist import (
    always_nav_hosts,
    effective_allowlist,
    expand_domain_companions,
    navigation_blocked_hosts,
)
from strict_browse.common.config import ALWAYS_BLOCK_DOMAINS, BrowseConfig, read_config
from strict_browse.common.paths import EXTENSION_XPI, INSTALL_DIR, PAUSE_FILE, STATE_DIR

POLICY_DIRS: tuple[Path, ...] = (
    Path("/usr/lib/firefox/distribution"),
    Path("/etc/firefox/policies"),
)

RETIRED_ADDON_ID = "strict-browse@local"
RETIRED_INSTALL_LOCATIONS = frozenset(
    location
    for path in (EXTENSION_XPI, INSTALL_DIR / "firefox-extension.xpi")
    for location in (str(path), path.as_uri())
)
MANAGED_POLICIES = ("DNSOverHTTPS", "WebsiteFilter")


def _host_patterns(host: str) -> list[str]:
    host = host.lower().rstrip(".")
    return [f"*://*.{host}/*", f"*://{host}/*"]


def _always_block_patterns() -> set[str]:
    patterns: set[str] = set()
    for host in expand_domain_companions(list(ALWAYS_BLOCK_DOMAINS)):
        patterns.update(_host_patterns(host))
    return patterns


def _always_nav_patterns() -> set[str]:
    patterns: set[str] = set()
    for host in always_nav_hosts():
        patterns.update(_host_patterns(host))
    return patterns


def website_filter_for_config(config: BrowseConfig) -> dict[str, list[str]] | None:
    if PAUSE_FILE.is_file():
        return None
    if config.youtube_curation:
        return {"Block": ["*://*/*"]}
    if config.mode != "strict":
        patterns = _always_block_patterns() | _always_nav_patterns()
        return {"Block": sorted(patterns)} if patterns else None
    if config.list_type == "blacklist":
        patterns: set[str] = set()
        for host in navigation_blocked_hosts(config.domains, "blacklist"):
            patterns.update(_host_patterns(host))
        patterns |= _always_nav_patterns()
        if not patterns:
            return None
        return {"Block": sorted(patterns)}
    if config.list_type == "whitelist":
        exceptions: set[str] = set()
        for host in effective_allowlist(config.domains):
            exceptions.update(_host_patterns(host))
        return {"Block": ["*://*/*"], "Exceptions": sorted(exceptions)}
    return None


def build_policies(config: BrowseConfig) -> dict:
    policies: dict = {"policies": {
        "DNSOverHTTPS": {"Enabled": False},
        # Firefox removes an already-installed add-on and prevents reinstall
        # when this exact ID has installation_mode=blocked.
        "ExtensionSettings": {RETIRED_ADDON_ID: {"installation_mode": "blocked"}},
    }}
    website_filter = website_filter_for_config(config)
    if website_filter:
        policies["policies"]["WebsiteFilter"] = website_filter
    return policies


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result: dict = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def _invalid_constant(value: str) -> None:
    raise ValueError(f"invalid JSON constant {value}")


def _read_object(path: Path) -> dict | None:
    try:
        with path.open(encoding="utf-8") as file:
            result = json.load(file, object_pairs_hook=_unique_object, parse_constant=_invalid_constant)
        if not isinstance(result, dict):
            raise ValueError("expected a JSON object")
        return result
    except FileNotFoundError:
        return None
    except ValueError as exc:
        raise ValueError(f"{path}: {exc}") from exc


def _atomic_write(path: Path, data: dict, mode: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    previous = path.stat() if path.exists() else None
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False,
    ) as file:
        temporary = Path(file.name)
        try:
            json.dump(data, file, indent=2, allow_nan=False)
            file.write("\n")
            file.flush()
            if previous is not None:
                owner = os.fstat(file.fileno())
                if (owner.st_uid, owner.st_gid) != (previous.st_uid, previous.st_gid):
                    os.fchown(file.fileno(), previous.st_uid, previous.st_gid)
                mode = stat.S_IMODE(previous.st_mode)
            os.fchmod(file.fileno(), mode)
            os.fsync(file.fileno())
            file.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def _retire_addon(policies: dict) -> None:
    install_entries = {*RETIRED_INSTALL_LOCATIONS, RETIRED_ADDON_ID}
    settings = policies.get("ExtensionSettings")
    if isinstance(settings, dict) and RETIRED_ADDON_ID in settings:
        retired = settings.pop(RETIRED_ADDON_ID)
        if isinstance(retired, dict) and isinstance(retired.get("install_url"), str):
            install_entries.add(retired["install_url"])
        if not settings:
            del policies["ExtensionSettings"]

    third_party = policies.get("3rdparty")
    if isinstance(third_party, dict):
        extensions = third_party.get("Extensions")
        if isinstance(extensions, dict) and RETIRED_ADDON_ID in extensions:
            del extensions[RETIRED_ADDON_ID]
            if not extensions:
                del third_party["Extensions"]
            if not third_party:
                del policies["3rdparty"]

    extensions = policies.get("Extensions")
    if isinstance(extensions, dict):
        changed = False
        for key in ("Install", "Locked", "Uninstall"):
            entries = extensions.get(key)
            if not isinstance(entries, list):
                continue
            retired_entries = install_entries if key == "Install" else {RETIRED_ADDON_ID}
            kept = [entry for entry in entries if not isinstance(entry, str) or entry not in retired_entries]
            if kept != entries:
                changed = True
                if kept:
                    extensions[key] = kept
                else:
                    del extensions[key]
        if changed and not extensions:
            del policies["Extensions"]


def _managed(policies: dict) -> dict:
    return {key: policies[key] for key in MANAGED_POLICIES if key in policies}


def _plan_update(path: Path, desired: dict | None) -> tuple:
    existing = _read_object(path)
    updated = deepcopy(existing) if existing is not None else {}
    policies = updated.get("policies", {})
    if not isinstance(policies, dict):
        raise ValueError(f"{path}: expected 'policies' to be a JSON object")
    state_path = STATE_DIR / "firefox-policy" / (quote(str(path), safe="") + ".json")
    state = _read_object(state_path)
    if state is not None and (
        not all(isinstance(state.get(key), dict) for key in ("original", "written"))
        or ("previous" in state and not isinstance(state["previous"], dict))
        or not isinstance(state.get("had_policies"), bool)
        or not isinstance(state.get("had_file"), bool)
    ):
        raise ValueError(f"{state_path}: invalid Firefox policy state")
    current = _managed(policies)
    original = current.copy() if state is None else _managed(state["original"])
    had_policies = "policies" in updated if state is None else state["had_policies"]
    had_file = existing is not None if state is None else state["had_file"]
    _retire_addon(policies)
    if desired is not None:
        settings = policies.setdefault("ExtensionSettings", {})
        if not isinstance(settings, dict):
            raise ValueError(f"{path}: expected 'ExtensionSettings' to be a JSON object")
        settings.update(desired["ExtensionSettings"])

    for key in MANAGED_POLICIES:
        current_value = _managed_value(current, key)
        if state is not None and not any(
            current_value == _managed_value(state[version], key)
            for version in ("written", "previous") if version in state
        ):
            # An administrator changed or removed this policy since our last write.
            if key in current:
                original[key] = current[key]
            else:
                original.pop(key, None)
        replacement = desired if desired is not None and key in desired else original
        if key in replacement:
            policies[key] = replacement[key]
        else:
            policies.pop(key, None)

    if policies or had_policies:
        updated["policies"] = policies
    else:
        updated.pop("policies", None)
    if desired is None:
        # An absent file may have been deliberately deleted. Do not recreate it.
        remaining = updated if existing is not None and (updated or had_file) else None
        return state_path, state, None, existing, remaining
    next_state = {
        "original": original,
        "written": _managed(policies),
        "had_policies": had_policies,
        "had_file": had_file,
    }
    return state_path, state, next_state, existing, updated


def _managed_value(values: dict, key: str) -> tuple:
    return (values[key],) if key in values else ()


def _update_firefox_policies(desired: dict | None) -> None:
    # Validate all inputs before changing any files. Resolve aliases so a symlink
    # is not replaced and the same underlying path is not processed twice.
    paths = dict.fromkeys((directory / "policies.json").resolve() for directory in POLICY_DIRS)
    plans = [(path, _plan_update(path, desired)) for path in paths]
    for path, (state_path, state, next_state, existing, updated) in plans:
        if next_state is not None and next_state != state:
            # Save the baseline before publishing. Until publishing succeeds,
            # either the old or the new policy can legitimately be on disk.
            previous = _managed((existing or {}).get("policies", {}))
            _atomic_write(state_path, {**next_state, "previous": previous}, 0o600)
        if updated != existing:
            if updated is None:
                path.unlink()
            else:
                _atomic_write(path, updated, 0o644)
        if next_state is None:
            state_path.unlink(missing_ok=True)
        elif next_state != state:
            _atomic_write(state_path, next_state, 0o600)


def write_firefox_policies(config: BrowseConfig) -> None:
    _update_firefox_policies(build_policies(config)["policies"])


def remove_firefox_policies() -> None:
    """Restore tracked administrator policies and retire exact legacy add-on entries."""
    _update_firefox_policies(None)


def main() -> int:
    config = read_config()
    if len(sys.argv) > 1 and sys.argv[1] == "--free":
        config = BrowseConfig()
    write_firefox_policies(config)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
