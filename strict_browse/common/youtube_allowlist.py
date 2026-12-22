"""Root-owned runtime approvals for individual YouTube videos, cleared on reboot."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import TypedDict
from urllib.parse import parse_qs, urlsplit

from strict_browse.common.config import _chattr_immutable
from strict_browse.common.paths import YOUTUBE_ALLOWLIST_FILE


class VideoRecord(TypedDict):
    title: str
    url: str
    channel: str
    duration: str
    views: str
    added_at: str


def validate_video_id(video_id: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        raise ValueError("Invalid videoId")
    return video_id


def normalize_video_id(value: str) -> str:
    """Accept an ID or a video URL, never a channel or playlist URL."""
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", value):
        return value
    if any(char.isspace() or ord(char) < 32 for char in value):
        raise ValueError("Invalid video URL")
    parsed = urlsplit(value)
    if (parsed.scheme not in {"http", "https"} or parsed.username is not None
            or parsed.password is not None or parsed.port not in {None, 80, 443}):
        raise ValueError("Invalid video URL")
    parts = parsed.path.split("/")
    if parsed.hostname == "youtu.be" and len(parts) == 2:
        return validate_video_id(parts[1])
    if parsed.hostname in {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}:
        if parsed.path == "/watch":
            ids = parse_qs(parsed.query, keep_blank_values=True).get("v", [])
            if len(ids) == 1:
                return validate_video_id(ids[0])
        if len(parts) == 3 and parts[1] in {"shorts", "embed", "live"}:
            return validate_video_id(parts[2])
    raise ValueError("Expected a YouTube video URL")


def new_video(video_id: str, title: str, url: str, *,
              channel: str = "", duration: str = "", views: str = "") -> VideoRecord:
    validate_video_id(video_id)
    for value in (channel, duration, views):
        if not isinstance(value, str) or len(value) > 200:
            raise ValueError("channel, duration and views must be strings of at most 200 characters")
    if normalize_video_id(url) != video_id:
        raise ValueError("URL does not match videoId")
    return {"title": title, "url": f"https://www.youtube.com/watch?v={video_id}",
            "channel": channel, "duration": duration, "views": views,
            "added_at": datetime.now(timezone.utc).isoformat()}


def load_allowlist() -> dict[str, VideoRecord]:
    """Read afresh for each poll; missing or malformed storage fails closed."""
    try:
        data = json.loads(YOUTUBE_ALLOWLIST_FILE.read_text())
        if not isinstance(data, dict):
            return {}
        records: dict[str, VideoRecord] = {}
        for video_id, record in data.items():
            validate_video_id(video_id)
            if not isinstance(record, dict) or not all(
                isinstance(record.get(key), str) for key in ("title", "url", "added_at")
            ):
                return {}
            canonical = new_video(video_id, record["title"], record["url"],
                                  channel=record.get("channel", ""),
                                  duration=record.get("duration", ""), views=record.get("views", ""))
            datetime.fromisoformat(record["added_at"])
            canonical["added_at"] = record["added_at"]
            records[video_id] = canonical
        return records
    except (ValueError, OSError):
        return {}


def save_allowlist(records: dict[str, VideoRecord]) -> None:
    """Atomically replace as root, restoring immutability even after failure."""
    path = YOUTUBE_ALLOWLIST_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as output:
            temporary = Path(output.name)
            os.chown(temporary, 0, 0)
            os.chmod(temporary, 0o600)
            json.dump(records, output, indent=2)
            output.flush()
            os.fsync(output.fileno())
        _chattr_immutable(path, False)
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
        if path.exists():
            _chattr_immutable(path, True)


def allowlist_revision(records: dict[str, VideoRecord]) -> str:
    """Opaque poll token; does not expose IDs or titles to config consumers."""
    return hashlib.sha256(json.dumps(records, sort_keys=True).encode()).hexdigest()
