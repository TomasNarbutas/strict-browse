"""Persistent strict-browse configuration."""

from __future__ import annotations

import json
import subprocess
from dataclasses import asdict, dataclass, field
from typing import Any

from strict_browse.common.paths import CONFIG_FILE, SESSION_FILE

# Blocked in every mode (free, strict, simple block). Never cleared.
ALWAYS_BLOCK_DOMAINS: tuple[str, ...] = (
    "pornhub.com",
    "tiktok.com",
)

SIMPLE_BLOCK_DOMAINS: tuple[str, ...] = (
    "chess.com",
    "facebook.com",
    "imdb.com",
    "instagram.com",
    "pornhub.com",
    "reddit.com",
    "stockanalysis.com",
    "tiktok.com",
    "vsembed.ru",
    "x.com",
)


@dataclass
class BrowseConfig:
    mode: str = "free"
    list_type: str = "whitelist"
    domains: list[str] = field(default_factory=list)
    youtube_protection: bool = True
    family_dns: bool = True
    youtube_playback: bool = True
    youtube_curation: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BrowseConfig:
        youtube_protection = data.get("youtube_protection", True)
        family_dns = data.get("family_dns", True)
        youtube_playback = data.get("youtube_playback", True)
        youtube_curation = data.get("youtube_curation", False)
        if not all(isinstance(flag, bool) for flag in (
            youtube_protection, family_dns, youtube_playback, youtube_curation,
        )):
            raise ValueError("Protection settings must be booleans")
        return cls(
            mode=str(data.get("mode", "free")),
            list_type=str(data.get("list_type", "whitelist")),
            domains=list(data.get("domains", [])),
            youtube_protection=youtube_protection,
            family_dns=family_dns,
            youtube_playback=youtube_playback,
            youtube_curation=youtube_curation,
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict())


def simple_block_config() -> BrowseConfig:
    return BrowseConfig(
        mode="strict",
        list_type="blacklist",
        domains=[*SIMPLE_BLOCK_DOMAINS, "youtube.com"],
    )


def youtube_whitelist_config() -> BrowseConfig:
    return BrowseConfig(
        mode="strict",
        list_type="blacklist",
        domains=list(SIMPLE_BLOCK_DOMAINS),
        youtube_playback=False,
        youtube_curation=True,
    )


# Compatibility for the separately maintained gate; no legacy filter behavior.
youtube_filter_config = youtube_whitelist_config


def _chattr_immutable(path, immutable: bool) -> None:
    flag = "+i" if immutable else "-i"
    subprocess.run(["chattr", flag, str(path)], check=False, capture_output=True)


def read_config() -> BrowseConfig:
    if not CONFIG_FILE.is_file():
        return BrowseConfig()
    try:
        return BrowseConfig.from_dict(json.loads(CONFIG_FILE.read_text()))
    except (json.JSONDecodeError, OSError):
        return BrowseConfig()


def write_config(config: BrowseConfig, *, lock: bool = False) -> None:
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    _chattr_immutable(CONFIG_FILE, False)
    CONFIG_FILE.write_text(config.to_json())
    CONFIG_FILE.chmod(0o444)
    SESSION_FILE.parent.mkdir(parents=True, exist_ok=True)
    SESSION_FILE.write_text(config.to_json())
    SESSION_FILE.chmod(0o444)
    if lock:
        _chattr_immutable(CONFIG_FILE, True)


def unlock_config() -> None:
    if CONFIG_FILE.is_file():
        _chattr_immutable(CONFIG_FILE, False)
        CONFIG_FILE.chmod(0o644)
