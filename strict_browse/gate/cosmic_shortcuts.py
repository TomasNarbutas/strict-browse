"""Temporarily disable COSMIC Super-key launcher shortcuts during the gate."""

from __future__ import annotations

from pathlib import Path

BACKUP_FILE = Path.home() / ".local/state/strict-browse-cosmic-shortcuts-backup"
CUSTOM_FILE = (
    Path.home() / ".config/cosmic/com.system76.CosmicSettings.Shortcuts/v1/custom"
)

# Overrides for cosmic-comp defaults that bypass the login gate.
GATE_DISABLE_ENTRIES = """(
    modifiers: [
        Super,
    ],
): Disable,
(
    modifiers: [
        Super,
    ],
    key: "slash",
): Disable,
(
    modifiers: [
        Super,
    ],
    key: "a",
): Disable,
(
    modifiers: [
        Super,
    ],
    key: "q",
): Disable,
(
    modifiers: [
        Super,
    ],
    key: "w",
): Disable,
(
    modifiers: [
        Super,
    ],
    key: "Tab",
): Disable,
"""


def cosmic_available() -> bool:
    return (Path.home() / ".config/cosmic").is_dir()


def _wrap_custom_entries(body: str) -> str:
    body = body.strip()
    if body.startswith("{") and body.endswith("}"):
        body = body[1:-1].strip()
    body = body.removesuffix(",").rstrip()
    if not body:
        return "{\n" + GATE_DISABLE_ENTRIES + "\n}\n"
    return "{\n" + body + ",\n" + GATE_DISABLE_ENTRIES + "\n}\n"


def install() -> bool:
    if not cosmic_available():
        return False
    CUSTOM_FILE.parent.mkdir(parents=True, exist_ok=True)
    BACKUP_FILE.parent.mkdir(parents=True, exist_ok=True)
    if BACKUP_FILE.is_file():
        # A previous gate run died without restoring; the backup is the only clean copy.
        original = BACKUP_FILE.read_text()
    else:
        original = CUSTOM_FILE.read_text() if CUSTOM_FILE.is_file() else ""
        BACKUP_FILE.write_text(original)
    CUSTOM_FILE.write_text(_wrap_custom_entries(original))
    return True


def restore() -> None:
    if not BACKUP_FILE.is_file():
        return
    original = BACKUP_FILE.read_text()
    if CUSTOM_FILE.is_file():
        if original:
            CUSTOM_FILE.write_text(original)
        else:
            CUSTOM_FILE.unlink(missing_ok=True)
    BACKUP_FILE.unlink(missing_ok=True)
