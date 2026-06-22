"""Persist reusable domain folders for the strict config UI."""

from __future__ import annotations

import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any

_DIR = os.path.dirname(os.path.abspath(__file__))
if _DIR not in sys.path:
    sys.path.insert(0, _DIR)

from domain_utils import normalize_domain_list

FOLDERS_PATH = Path.home() / ".config" / "strict-browse" / "folders.json"


def _ensure_parent() -> None:
    FOLDERS_PATH.parent.mkdir(parents=True, exist_ok=True)


def load_folders() -> list[dict[str, Any]]:
    if not FOLDERS_PATH.is_file():
        return []
    try:
        data = json.loads(FOLDERS_PATH.read_text())
    except (json.JSONDecodeError, OSError):
        return []
    folders = data.get("folders", [])
    if not isinstance(folders, list):
        return []
    return folders


def save_folders(folders: list[dict[str, Any]]) -> None:
    _ensure_parent()
    FOLDERS_PATH.write_text(json.dumps({"folders": folders}, indent=2))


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
