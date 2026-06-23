"""Gate client for the enforcer Unix socket API."""

from __future__ import annotations

from typing import Any

from strict_browse.common.config import BrowseConfig
from strict_browse.enforcer.api import request
from strict_browse.enforcer.session import GateError


class GateClient:
    def __init__(self) -> None:
        self.token: str | None = None

    def open(self) -> None:
        response = request("open_gate")
        if not response.get("ok"):
            raise GateError(response.get("error", "could not open gate"))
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
            raise GateError(response.get("error", "could not apply free mode"))

    def apply_strict(self, config: BrowseConfig) -> None:
        self._ensure_token()
        response = request("apply_strict", token=self.token, config=config.to_dict())
        if not response.get("ok"):
            raise GateError(response.get("error", "could not apply strict mode"))

    def _ensure_token(self) -> None:
        if not self.token:
            raise GateError("Gate session is not open")
