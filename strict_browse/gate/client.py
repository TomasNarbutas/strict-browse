"""Gate client for the enforcer Unix socket API."""

from __future__ import annotations

from typing import TypedDict

from strict_browse.common.config import BrowseConfig
from strict_browse.enforcer.api import request
from strict_browse.enforcer.session import GateError


class YoutubeVideo(TypedDict):
    video_id: str
    title: str
    url: str


class RetryAfter(GateError):
    def __init__(self, seconds: int) -> None:
        super().__init__(f"retry_after:{seconds}")
        self.seconds = seconds


def _apply_error(error: str) -> None:
    if error.startswith("retry_after:"):
        raise RetryAfter(int(error.partition(":")[2]))
    raise GateError(error)


class GateClient:
    def __init__(self) -> None:
        self.token: str | None = None

    def open(self) -> None:
        response = request("open_gate")
        if not response.get("ok"):
            raise GateError(response.get("error", "could not open gate"))
        self.token = response["token"]

    def open_lockdown(self) -> None:
        response = request("open_lockdown_gate")
        if not response.get("ok"):
            raise GateError(response.get("error", "could not open lockdown gate"))
        self.token = response["token"]

    def read_config(self) -> BrowseConfig:
        self._ensure_token()
        response = request("read_config", token=self.token)
        if not response.get("ok"):
            raise GateError(response.get("error", "could not read config"))
        return BrowseConfig.from_dict(response["config"])

    def apply_free(self) -> None:
        self._ensure_token()
        response = request("apply_free", token=self.token)
        if not response.get("ok"):
            _apply_error(response.get("error", "could not apply free mode"))

    def apply_strict(self, config: BrowseConfig) -> None:
        self._ensure_token()
        response = request("apply_strict", token=self.token, config=config.to_dict())
        if not response.get("ok"):
            _apply_error(response.get("error", "could not apply strict mode"))

    def get_lockdown(self) -> dict:
        response = request("get_lockdown")
        if not response.get("ok"):
            raise GateError(response.get("error", "could not read lockdown state"))
        return response

    def list_youtube_whitelist(self) -> list[YoutubeVideo]:
        self._ensure_token()
        response = request("list_youtube_whitelist", token=self.token)
        if not response.get("ok"):
            raise GateError(response.get("error", "could not list YouTube whitelist"))
        return response["videos"]

    def remove_youtube_whitelist(self, video_id: str) -> None:
        self._ensure_token()
        response = request("remove_youtube_whitelist", token=self.token, config={"video_id": video_id})
        if not response.get("ok"):
            raise GateError(response.get("error", "could not remove YouTube video"))

    def apply_lockdown(self, until_iso: str) -> None:
        self._ensure_token()
        response = request("apply_lockdown", token=self.token, until=until_iso)
        if not response.get("ok"):
            raise GateError(response.get("error", "could not apply lockdown"))

    def release_lockdown(self) -> None:
        self._ensure_token()
        response = request("release_lockdown", token=self.token)
        if not response.get("ok"):
            raise GateError(response.get("error", "could not release lockdown"))

    def _ensure_token(self) -> None:
        if not self.token:
            raise GateError("Gate session is not open")
