"""Persistent strict-browse configuration."""

from __future__ import annotations

import json
import subprocess
from dataclasses import asdict, dataclass, field
from typing import Any

from strict_browse.common.paths import CONFIG_FILE, SESSION_FILE

SIMPLE_BLOCK_DOMAINS: tuple[str, ...] = (
    "youtube.com",
    "tiktok.com",
    "instagram.com",
    "x.com",
    "facebook.com",
    "reddit.com",
)


@dataclass
class BrowseConfig:
    mode: str = "free"
    list_type: str = "whitelist"
    domains: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BrowseConfig:
        return cls(
            mode=str(data.get("mode", "free")),
            list_type=str(data.get("list_type", "whitelist")),
            domains=list(data.get("domains", [])),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict())


def simple_block_config() -> BrowseConfig:
    return BrowseConfig(
        mode="strict",
        list_type="blacklist",
        domains=list(SIMPLE_BLOCK_DOMAINS),
    )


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
