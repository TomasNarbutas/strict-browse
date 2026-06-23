"""Reusable domain folders for the gate UI."""

from __future__ import annotations

import json
import uuid
from typing import Any

from strict_browse.common.domains import normalize_domain_list
from strict_browse.common.paths import FOLDERS_FILE


def load_folders() -> list[dict[str, Any]]:
    if not FOLDERS_FILE.is_file():
        return []
    try:
        data = json.loads(FOLDERS_FILE.read_text())
    except (json.JSONDecodeError, OSError):
        return []
    folders = data.get("folders", [])
    return folders if isinstance(folders, list) else []


def save_folders(folders: list[dict[str, Any]]) -> None:
    FOLDERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    FOLDERS_FILE.write_text(json.dumps({"folders": folders}, indent=2))


def new_folder(name: str, domains: list[str]) -> dict[str, Any]:
    return {
        "id": uuid.uuid4().hex,
        "name": name.strip(),
        "domains": normalize_domain_list(domains),
    }


def upsert_folder(folders: list[dict[str, Any]], folder: dict[str, Any]) -> list[dict[str, Any]]:
    updated = [f for f in folders if f.get("id") != folder.get("id")]
    updated.append(folder)
    return sorted(updated, key=lambda f: f.get("name", "").lower())


def remove_folder(folders: list[dict[str, Any]], folder_id: str) -> list[dict[str, Any]]:
    return [f for f in folders if f.get("id") != folder_id]
